"""Fetch stable Project Money releases and install them beside the local database."""
import hashlib
import io
import json
import os
import re
import shutil
import stat
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import time_ns
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

REPOSITORY = "MichelSavadim/project-money-pc"
REPOSITORY_URL = f"https://github.com/{REPOSITORY}"
VERSION_PATTERN = r"v?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})"
MAX_ARCHIVE = 24 * 1024 * 1024
MAX_EXTRACTED = 48 * 1024 * 1024
MAX_INSTALLER = 128 * 1024 * 1024
WINDOWS_INSTALLER = "ProjectMoney-Setup-x64.exe"
REQUIRED_FILES = {
    "app.py", "ledger.py", "launcher.py", "updater.py", "update_ui.py",
    *{f"assets/categorias/{name}.png" for name in (
        "alimentacao", "casa", "compras", "lazer", "outros", "salario", "saude", "transporte"
    )},
}
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
)}


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class Release:
    tag: str
    version: tuple[int, int, int]

    @property
    def url(self):
        return f"{REPOSITORY_URL}/releases/tag/{self.tag}"


def data_directory():
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Project Money"


def parse_version(value):
    match = re.fullmatch(VERSION_PATTERN, value)
    if not match:
        raise ValueError("Versão inválida. Use o formato vMAJOR.MINOR.PATCH.")
    return tuple(map(int, match.groups()))


def version_text(version):
    return ".".join(map(str, version))


def read_version(directory):
    return parse_version((directory / "VERSION").read_text(encoding="utf-8-sig").strip())


class GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        url = urlsplit(new_url)
        allowed_hosts = {"github.com", "codeload.github.com", "release-assets.githubusercontent.com"}
        if url.scheme != "https" or url.netloc not in allowed_hosts:
            raise UpdateError("O GitHub retornou um endereço inesperado para a atualização.")
        return super().redirect_request(request, response, code, message, headers, new_url)


def _github_get(url):
    request = Request(url, headers={
        "User-Agent": "Project-Money-PC-Updater",
    })
    return build_opener(GitHubRedirect()).open(request, timeout=12)


def latest_release(current_version):
    try:
        # The public redirect can be cached even after a release is published.
        with _github_get(f"{REPOSITORY_URL}/releases/latest?check={time_ns()}") as response:
            url = urlsplit(response.geturl())
        if url.netloc != "github.com" or url.scheme != "https":
            raise UpdateError("O GitHub retornou um endereço inesperado para a release.")
        expected = f"/{REPOSITORY}/releases".casefold()
        if url.path.casefold().rstrip("/") == expected:
            return None
        prefix, separator, tag = url.path.rpartition("/tag/")
        if not separator or prefix.casefold() != expected:
            raise UpdateError("O GitHub não retornou uma identificação de versão válida.")
        published = parse_version(tag)
    except HTTPError as error:
        if error.code == 404:
            return None
        raise UpdateError(f"O GitHub retornou HTTP {error.code} na busca de atualizações.") from error
    except OSError as error:
        raise UpdateError("Não foi possível consultar o GitHub. Verifique a conexão e tente novamente.") from error
    except ValueError as error:
        raise UpdateError("A última release precisa ter uma tag no formato vMAJOR.MINOR.PATCH.") from error
    return Release(tag, published) if published > current_version else None


class _NotesParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.parts.append("\n• ")
        elif tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("p", "pre", "ul", "ol", "h1", "h2", "h3", "h4"):
            self.parts.append("\n\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        rendered = "".join(self.parts).strip()
        return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", rendered)


def _release_notes(release):
    try:
        with _github_get(f"{REPOSITORY_URL}/releases.atom?check={time_ns()}") as response:
            feed = response.read(1024 * 1024 + 1)
        if len(feed) > 1024 * 1024:
            return ""
        atom = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in ElementTree.fromstring(feed).findall("atom:entry", atom):
            links = entry.findall("atom:link", atom)
            if any(link.get("href") == release.url for link in links):
                parser = _NotesParser()
                parser.feed(entry.findtext("atom:content", default="", namespaces=atom))
                return parser.text()[:16000]
    except (OSError, ElementTree.ParseError, UpdateError):
        pass
    return ""


def _valid_installation(directory, version):
    try:
        return read_version(directory) == version and all(
            (directory / name).is_file() for name in REQUIRED_FILES
        )
    except (OSError, ValueError):
        return False


def launch_directory(base, data_dir):
    current = read_version(base)
    versions = data_dir / "versions"
    try:
        candidates = list(versions.iterdir())
    except FileNotFoundError:
        return base
    selected = base
    for candidate in candidates:
        try:
            version = parse_version(candidate.name)
        except ValueError:
            continue
        if version > current and _valid_installation(candidate, version):
            selected, current = candidate, version
    return selected


def _runtime_paths(archive):
    members = archive.infolist()
    if not members or len(members) > 2048 or sum(entry.file_size for entry in members) > MAX_EXTRACTED:
        raise UpdateError("O pacote da release excede o tamanho esperado.")
    root = members[0].filename.split("/", 1)[0]
    seen = set()
    for entry in members:
        if entry.is_dir():
            continue
        parts = entry.filename.split("/")
        if len(parts) < 2 or parts[0] != root or stat.S_ISLNK(entry.external_attr >> 16):
            raise UpdateError("Estrutura de arquivos inválida na release.")
        relative = parts[1:]
        name = "/".join(relative)
        python_module = len(relative) == 1 and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.py", name)
        if not python_module and relative[0] != "assets":
            continue
        if any(
            not re.fullmatch(r"[A-Za-z0-9_.-]+", part) or part.endswith(".")
            or part.split(".")[0].upper() in WINDOWS_RESERVED
            for part in relative
        ):
            raise UpdateError("O pacote contém um caminho de arquivo inválido.")
        if name.casefold() in seen:
            raise UpdateError("O pacote contém arquivos duplicados.")
        seen.add(name.casefold())
        yield entry, Path(*relative)


def install_release(release, data_dir):
    if parse_version(release.tag) != release.version:
        raise UpdateError("A tag não corresponde à versão solicitada.")
    versions = data_dir / "versions"
    version = version_text(release.version)
    target = versions / f"v{version}"
    try:
        if _valid_installation(target, release.version):
            return target
        versions.mkdir(parents=True, exist_ok=True)
        with _github_get(f"{REPOSITORY_URL}/archive/refs/tags/{release.tag}.zip") as response:
            compressed = response.read(MAX_ARCHIVE + 1)
        if len(compressed) > MAX_ARCHIVE:
            raise UpdateError("O pacote da atualização é maior do que o esperado.")
        with TemporaryDirectory(prefix=".download-", dir=versions) as temporary:
            staging = Path(temporary) / "app"
            staging.mkdir()
            with ZipFile(io.BytesIO(compressed)) as archive:
                for entry, relative in _runtime_paths(archive):
                    destination = staging / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(entry) as source, destination.open("xb") as output:
                        shutil.copyfileobj(source, output)
            (staging / "VERSION").write_text(version + "\n", encoding="ascii")
            if not _valid_installation(staging, release.version):
                raise UpdateError("A release não contém todos os arquivos necessários para abrir o app.")
            notes = _notes_text(release)
            (staging / "UPDATE_NOTES.txt").write_text(notes, encoding="utf-8")
            (staging / "UPDATE_TAG").write_text(release.tag + "\n", encoding="ascii")
            try:
                staging.rename(target)
            except OSError:
                if not _valid_installation(target, release.version):
                    raise
        return target
    except (OSError, BadZipFile, RuntimeError, NotImplementedError) as error:
        raise UpdateError("Não foi possível instalar a release. A versão atual continua disponível.") from error


def _notes_text(release):
    return _release_notes(release) or "Consulte os detalhes desta versão na página da release no GitHub."


def windows_notes_path(data_dir, version):
    return data_dir / "release-notes" / f"v{version_text(version)}.json"


def download_windows_installer(release, data_dir):
    if parse_version(release.tag) != release.version:
        raise UpdateError("A tag não corresponde à versão solicitada.")
    asset = f"{REPOSITORY_URL}/releases/download/{release.tag}/{WINDOWS_INSTALLER}"
    installer = None
    try:
        with _github_get(asset + ".sha256") as response:
            checksum_file = response.read(257).decode("ascii").strip()
        checksum = re.fullmatch(r"([0-9a-fA-F]{64})(?:[ \t]+\*?ProjectMoney-Setup-x64\.exe)?", checksum_file)
        if not checksum:
            raise UpdateError("A release não fornece uma soma de verificação válida para o instalador.")
        digest = hashlib.sha256()
        size = 0
        with NamedTemporaryFile(prefix="ProjectMoney-Setup-", suffix=".exe", delete=False) as output:
            installer = Path(output.name)
            with _github_get(asset) as response:
                while chunk := response.read(256 * 1024):
                    size += len(chunk)
                    if size > MAX_INSTALLER:
                        raise UpdateError("O instalador da atualização é maior do que o esperado.")
                    digest.update(chunk)
                    output.write(chunk)
        if digest.hexdigest() != checksum[1].lower():
            raise UpdateError("O instalador baixado não corresponde à soma de verificação da release.")

        receipt = windows_notes_path(data_dir, release.version)
        receipt.parent.mkdir(parents=True, exist_ok=True)
        notes = json.dumps({"tag": release.tag, "notes": _notes_text(release)}, ensure_ascii=False)
        with TemporaryDirectory(prefix=".notes-", dir=receipt.parent) as temporary:
            staged = Path(temporary) / receipt.name
            staged.write_text(notes, encoding="utf-8")
            staged.replace(receipt)
        return installer
    except HTTPError as error:
        if installer:
            installer.unlink(missing_ok=True)
        if error.code == 404:
            raise UpdateError("O instalador para Windows ainda não foi publicado nesta release.") from error
        raise UpdateError(f"O GitHub retornou HTTP {error.code} ao baixar o instalador.") from error
    except (OSError, UnicodeError, UpdateError) as error:
        if installer:
            installer.unlink(missing_ok=True)
        if isinstance(error, UpdateError):
            raise
        raise UpdateError("Não foi possível preparar o instalador para Windows.") from error
