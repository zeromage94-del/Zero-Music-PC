"""Editor rápido de tags (título, artista, álbum e capa embutida) para arquivos FLAC/MP3/M4A."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class TrackTags:
    title: str = ''
    artist: str = ''
    album: str = ''
    has_cover: bool = False


def _detect_image_mime(data: bytes) -> str:
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    if data.startswith(b'RIFF') and len(data) >= 12 and data[8:12] == b'WEBP':
        return 'image/webp'
    raise ValueError('Formato de imagem de capa não suportado (use JPEG ou PNG).')


def read_track_tags(filepath: Path) -> TrackTags:
    if not filepath.is_file():
        raise FileNotFoundError(f'Arquivo não encontrado: {filepath}')
    from mutagen import File
    easy = File(filepath, easy=True)
    raw = File(filepath)
    title = str((easy.get('title') or [filepath.stem])[0]).strip() if easy else filepath.stem
    artist = str((easy.get('artist') or [''])[0]).strip() if easy else ''
    album = str((easy.get('album') or [''])[0]).strip() if easy else ''
    has_cover = False
    if raw is not None:
        if getattr(raw, 'pictures', None):
            has_cover = True
        elif raw.tags:
            has_cover = 'covr' in raw.tags or any(
                str(k).startswith(('APIC', 'metadata_block_picture')) for k in raw.tags.keys()
            )
    return TrackTags(title=title, artist=artist, album=album, has_cover=has_cover)


def write_track_tags(
    filepath: Path,
    *,
    title: str | None = None,
    artist: str | None = None,
    album: str | None = None,
    cover_bytes: bytes | None = None,
) -> TrackTags:
    if not filepath.is_file() or filepath.stat().st_size <= 0:
        raise ValueError('Arquivo de áudio inválido ou vazio.')
    ext = filepath.suffix.lower()
    if ext == '.flac':
        from mutagen.flac import FLAC, Picture
        audio = FLAC(filepath)
        if title is not None:
            audio['title'] = [title.strip()]
        if artist is not None:
            audio['artist'] = [artist.strip()]
        if album is not None:
            audio['album'] = [album.strip()]
        if cover_bytes:
            mime = _detect_image_mime(cover_bytes)
            pic = Picture()
            pic.type = 3
            pic.mime = mime
            pic.desc = 'Cover (front)'
            pic.data = cover_bytes
            audio.clear_pictures()
            audio.add_picture(pic)
        audio.save()
        return read_track_tags(filepath)

    if ext == '.mp3':
        from mutagen.id3 import APIC, ID3, TALB, TIT2, TPE1, ID3NoHeaderError
        try:
            tags = ID3(filepath)
        except ID3NoHeaderError:
            tags = ID3()
        if title is not None:
            tags.delall('TIT2')
            tags.add(TIT2(encoding=3, text=title.strip()))
        if artist is not None:
            tags.delall('TPE1')
            tags.add(TPE1(encoding=3, text=artist.strip()))
        if album is not None:
            tags.delall('TALB')
            tags.add(TALB(encoding=3, text=album.strip()))
        if cover_bytes:
            mime = _detect_image_mime(cover_bytes)
            tags.delall('APIC')
            tags.add(APIC(encoding=3, mime=mime, type=3, desc='Cover', data=cover_bytes))
        tags.save(filepath)
        return read_track_tags(filepath)

    from mutagen import File
    easy = File(filepath, easy=True)
    if easy is None:
        raise ValueError(f'Formato não suportado para edição de tags: {ext}')
    if title is not None:
        easy['title'] = [title.strip()]
    if artist is not None:
        easy['artist'] = [artist.strip()]
    if album is not None:
        easy['album'] = [album.strip()]
    easy.save()
    return read_track_tags(filepath)
