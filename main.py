"""Треки из Яндекс Музыки: «Мне нравится» и свои плейлисты сохраняет в txt «Исполнитель - Название». Такой файл принимают сервисы переноса в SoundCloud."""
import base64, ctypes, os, re, subprocess, sys, time, webbrowser
from ctypes import wintypes
from pathlib import Path

VERSION = "1.0.0"
EXE = getattr(sys, "frozen", False)                  # собрано в один exe
HERE = Path(sys.executable if EXE else __file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
from rich import box
from rich.console import Console
from rich.markup import escape
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn
from rich.table import Table
from yandex_music import Client
from yandex_music.exceptions import DeviceAuthError, NetworkError, UnauthorizedError, YandexMusicError

OUT, KEY = HERE / "Мои треки", HERE / "вход.dat"
PARTS = OUT / "Для SoundCloud"
LIMIT, PACK = 500, 200                 # больше 500 треков в один плейлист SoundCloud не переносится; по 200 спрашиваем у Яндекса
IMPORT = "https://www.tunemymusic.com/ru/transfer/text-file-to-soundcloud"
con = Console(highlight=False)


# ---------- вход ----------
class Blob(ctypes.Structure):
    _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def crypt(data: bytes, lock: bool) -> bytes:
    """Шифрование Windows: файл входа откроется только на этом компьютере и под этим пользователем."""
    src, out = Blob(len(data), ctypes.create_string_buffer(data, len(data))), Blob()
    f = ctypes.windll.crypt32.CryptProtectData if lock else ctypes.windll.crypt32.CryptUnprotectData
    if not f(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
        raise OSError("Windows не открыла файл входа")
    try:
        return ctypes.string_at(out.p, out.n)
    finally:
        ctypes.windll.kernel32.LocalFree(out.p)


def saved() -> str | None:
    try:
        return crypt(base64.b64decode(KEY.read_bytes()), False).decode()
    except (OSError, ValueError):
        return None


def login() -> str:
    """Код вводится на сайте Яндекса, пароль программа не видит."""
    c = Client()
    while True:
        d = c.request_device_code(device_name="Tracks to TXT")
        con.print(f"\n  1. Открой [cyan]{d.verification_url}[/] (сейчас откроется само)\n  2. Введи код  [bold green]{d.user_code}[/]\n  3. Подтверди вход и вернись сюда\n\n  [dim]Жду…[/]")
        webbrowser.open(d.verification_url)
        end = time.time() + (d.expires_in or 300)
        while time.time() < end:
            time.sleep(d.interval or 5)
            try:
                t = c.poll_device_token(d.device_code)
            except DeviceAuthError as e:
                if "denied" in str(e):
                    raise
                break                    # код протух
            except NetworkError:
                continue
            if t:
                KEY.write_bytes(base64.b64encode(crypt(t.access_token.encode(), True)))
                return t.access_token
        con.print("\n  [yellow]Код устарел, вот новый.[/]")


def enter() -> Client:
    while True:
        try:
            c = Client(saved() or login()).init()
            if c.account_uid:
                return c
        except UnauthorizedError:
            pass
        KEY.unlink(missing_ok=True)      # вход больше не действует


# ---------- треки ----------
def again(f, *a, **k):
    """Яндекс иногда не отвечает с первого раза."""
    for i in range(4):
        try:
            return f(*a, **k)
        except UnauthorizedError:
            raise
        except NetworkError:
            if i == 3:
                raise
            time.sleep(1 + i * 2)


def line(t) -> str | None:
    """«Исполнитель - Название (версия)» одной строкой."""
    one = lambda s: re.sub(r"\s+", " ", s or "").strip()
    who, what, ver = ", ".join(one(a.name) for a in t.artists if one(a.name)) or one(getattr(t, "ugc_artist_name", "")), one(t.title), one(t.version)
    if not what:
        return None
    if ver and ver.lower() not in what.lower():
        what += f" ({ver})"
    return f"{who} - {what}" if who else what


def load(c: Client, short: list, step=lambda n: None) -> tuple[list[str], int]:
    """Строки в том же порядке, что в Яндексе, и сколько треков Яндекс уже удалил."""
    out, lost = [], 0
    for i in range(0, len(short), PACK):
        part = short[i:i + PACK]
        ask = [s.track_id for s in part if not (s.track and s.track.title)]
        got = {str(t.id): t for t in (again(c.tracks, ask) if ask else [])}
        for s in part:
            t = s.track if s.track and s.track.title else got.get(str(s.id))
            x = line(t) if t else None
            if x:
                out.append(x)
            else:
                lost += 1
        step(len(part))
    return out, lost


def lists(c: Client) -> list[dict]:
    """«Мне нравится» и плейлисты, которые создал сам."""
    a = [dict(name="Мне нравится", kind=None, n=len(again(c.users_likes_tracks).tracks))]
    for p in again(c.users_playlists_list):
        if p.owner and str(p.owner.uid) == str(c.account_uid) and p.kind != 3:      # 3 — это и есть «Мне нравится»
            a.append(dict(name=p.title or "Без названия", kind=p.kind, n=p.track_count or 0))
    return a


def short(c: Client, x: dict) -> list:
    return again(c.users_likes_tracks).tracks if x["kind"] is None else again(c.users_playlists, x["kind"], c.account_uid).tracks


# ---------- файлы ----------
def safe(name: str) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name)
    s = re.sub(r"\s+", " ", s).strip(" .")[:80].strip(" .") or "Без названия"
    return s + "_" if re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", s) else s


def uniq(rows: list[str]) -> list[str]:
    return list({r.lower(): r for r in reversed(rows)}.values())[::-1]


def put(name: str, rows: list[str]):
    """Полный список. Если он больше 500, рядом те же треки частями: столько влезает в один плейлист SoundCloud."""
    OUT.mkdir(exist_ok=True)
    (OUT / f"{name}.txt").write_text("\n".join(rows) + "\n", "utf-8")
    for f in PARTS.glob("*.txt"):        # части от прошлого раза
        if re.fullmatch(re.escape(name) + r" \d+ из \d+\.txt", f.name):
            f.unlink()
    n = -(-len(rows) // LIMIT)
    if n > 1:
        PARTS.mkdir(exist_ok=True)
        for i in range(n):
            (PARTS / f"{name} {i + 1} из {n}.txt").write_text("\n".join(rows[i * LIMIT:(i + 1) * LIMIT]) + "\n", "utf-8")


def export(c: Client, xs: list[dict], every: bool) -> bool:
    full, used, lost, files = [], {"все треки"}, 0, []
    con.print()
    with Progress(TextColumn("  {task.description}"), BarColumn(28), MofNCompleteColumn(), console=con) as b:
        for x in xs:
            t = b.add_task(escape(x["name"][:40]), total=x["n"] or None)
            s = short(c, x)
            b.update(t, total=len(s))
            rows, bad = load(c, s, lambda n: b.advance(t, n))
            lost += bad
            rows = uniq(rows)
            if not rows:
                continue
            name = base = safe(x["name"])
            k = 2
            while name.lower() in used:  # два плейлиста с одним названием
                name, k = f"{base} ({k})", k + 1
            used.add(name.lower())
            put(name, rows)
            files.append((name, len(rows)))
            full += rows
    if not files:
        con.print("\n  Тут нет треков, сохранять нечего.")
        return False
    if every and len(files) > 1:
        full = uniq(full)
        put("Все треки", full)
        files.append(("Все треки", len(full)))
    con.print("\n  [bold green]Готово.[/] Файлы в папке «Мои треки»:")
    for name, n in files:
        con.print(f"  [green]+[/] {escape(name)}.txt  [dim]{n}" + (", есть части по 500 для SoundCloud" if n > LIMIT else "") + "[/]")
    if lost:
        con.print(f"  [dim]Без названия или уже удалены из Яндекса: {lost}[/]")
    return True


# ---------- окно ----------
def menu(c: Client, xs: list[dict]):
    t = Table(box=box.ROUNDED, border_style="cyan")
    t.add_column("№", justify="right", style="cyan")
    t.add_column("Список", min_width=40)
    t.add_column("Треков", justify="right")
    for i, x in enumerate(xs, 1):
        t.add_row(str(i), escape(x["name"]), str(x["n"]))
    con.print(f"\n  [bold cyan]ТРЕКИ ИЗ ЯНДЕКС МУЗЫКИ[/] [dim]{VERSION}   «Мне нравится» и плейлисты → txt → SoundCloud[/]\n")
    con.print(t)
    con.print(f"  [dim]Аккаунт: {escape(str(c.me.account.login or c.me.account.display_name or ''))}[/]\n" if c.me and c.me.account else "")
    con.print("  [green]Enter[/] сохранить всё   [green]1 3[/] только выбранное   [green]п[/] перенести в SoundCloud\n  [green]о[/] открыть папку       [green]с[/] сменить аккаунт     [green]в[/] выход")


def move():
    con.print("\n  Сайт сделает плейлист в SoundCloud из твоего txt:\n  1. Перетащи файл из папки «Мои треки». Больше 500 треков: бери части из «Для SoundCloud»\n  2. Проверь список, выбери SoundCloud и войди в него\n  3. Запусти перенос. Бесплатно сайт переносит 500 треков\n\n  Готовый список ищи в SoundCloud среди плейлистов, а не в лайках.\n")
    if any(OUT.glob("*.txt")):
        folder()
        webbrowser.open(IMPORT)
    else:
        con.print("  [yellow]Сначала сохрани треки: Enter в меню.[/]")


def folder():
    OUT.mkdir(exist_ok=True)
    subprocess.Popen(["explorer", str(OUT)])


def main():
    ctypes.windll.kernel32.SetConsoleTitleW("Треки из Яндекс Музыки")
    os.system("mode con cols=100 lines=40 >nul 2>nul")
    c = xs = None
    while True:
        try:
            if not c:
                con.clear()
                con.print("\n  [bold cyan]ТРЕКИ ИЗ ЯНДЕКС МУЗЫКИ[/]")
                c = enter()
            xs = xs or lists(c)
            con.clear()
            menu(c, xs)
            a = con.input("\n  > ").strip().lower()
            ns = [int(n) for n in re.findall(r"\d+", a)]
            if a in ("в", "d", "q", "0", "выход"):
                return
            if a in ("с", "c"):
                KEY.unlink(missing_ok=True)
                c = xs = None
                continue
            if a in ("о", "o", "j"):
                folder()
                continue
            if a in ("п", "g"):
                move()
            elif not a:
                export(c, xs, True)
            elif ns and re.fullmatch(r"[\d\s,.]+", a) and all(1 <= n <= len(xs) for n in ns):
                export(c, [xs[n - 1] for n in dict.fromkeys(ns)], False)
            else:
                con.print("  Не понял. Нажми Enter, чтобы сохранить всё, или напиши номер.")
        except KeyboardInterrupt:
            if not c:
                return
            con.print("\n  Остановил.")
        except UnauthorizedError:
            KEY.unlink(missing_ok=True)
            c = xs = None
            con.print("\n  [yellow]Яндекс просит войти заново.[/]")
        except DeviceAuthError:
            con.print("\n  [yellow]Вход отклонён.[/]")
        except NetworkError:
            con.print("\n  [yellow]Яндекс не отвечает. Проверь интернет, а если включён VPN, выключи его.[/]")
        except YandexMusicError as e:
            con.print(f"\n  [red]Яндекс ответил непонятно:[/] {escape(str(e)[:200])}")
        except OSError as e:
            con.print(f"\n  [red]Не могу записать файл:[/] {escape(str(e)[:200])}")
        con.input("\n  Enter: дальше ")


if __name__ == "__main__":
    for x in (sys.stdout, sys.stderr):
        x.reconfigure(encoding="utf-8", errors="replace")
    try:
        print(VERSION) if sys.argv[1:] == ["--version"] else main()
    except (KeyboardInterrupt, EOFError):
        pass
