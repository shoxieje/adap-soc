"""Synthetic media for tests: images and clips built at run time, so no media file lives in git."""

import io
from collections.abc import Callable
from fractions import Fraction

import av
from PIL import Image, ImageChops


def make_jpeg(w: int, h: int, *, exif: bool = False) -> bytes:
    img = Image.new("RGB", (w, h), (90, 120, 150))
    out = io.BytesIO()
    if exif:
        e = Image.Exif()
        e[0x0112] = 6  # orientation: rotate 90° clockwise to view
        img.save(out, "JPEG", quality=95, exif=e)
    else:
        img.save(out, "JPEG", quality=95)
    return out.getvalue()


def make_clip(
    *,
    fmt: str = "webm",
    codec: str = "libvpx",
    seconds: float = 6.0,
    fps: int = 30,
    size: tuple[int, int] = (640, 480),
    drop: Callable[[float], bool] = lambda _t: False,
    declared: tuple[int, int] | None = None,
) -> bytes:
    """A clip with real timestamps; `drop(t)` leaves frames out (a freeze or a splice).
    `declared` writes a different frame size into the container header than the encoded
    frames carry (a crafted upload)."""
    encoder = av.CodecContext.create(codec, "w")
    assert isinstance(encoder, av.VideoCodecContext)
    encoder.width, encoder.height = size
    encoder.pix_fmt = "yuv420p"
    encoder.time_base = Fraction(1, 1000)
    encoder.framerate = Fraction(fps)
    out = io.BytesIO()
    with av.open(out, "w", format=fmt) as container:
        stream = container.add_stream(codec, rate=fps)
        assert isinstance(stream, av.VideoStream)
        stream.width, stream.height = declared or size
        stream.pix_fmt = "yuv420p"
        stream.time_base = Fraction(1, 1000)
        if declared is None:
            encoder = stream.codec_context
        base = Image.linear_gradient("L").resize(size).convert("RGB")
        for i in range(round(seconds * fps)):
            t = i / fps
            if drop(t):
                continue
            frame = av.VideoFrame.from_image(ImageChops.offset(base, i * 4, 0))  # type: ignore[no-untyped-call]
            frame.pts = round(t * 1000)
            frame.time_base = Fraction(1, 1000)
            for packet in encoder.encode(frame):
                packet.stream = stream
                container.mux(packet)
        for packet in encoder.encode(None):
            packet.stream = stream
            container.mux(packet)
    return out.getvalue()
