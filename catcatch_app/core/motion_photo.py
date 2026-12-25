"""
StarStream Multi-OS Live Photo / Motion Photo (动态实况图) Builder
支持按不同手机系统封装对应原生动态实况格式，同时支持通用动图 (.gif) 与苹果实况包 (.livp)：
  - google / xiaomi : Google Motion Photo v2 + MicroVideo v1 (MVIMG_*.jpg)
  - vivo            : vivo / iQOO OriginOS (IMG_*.jpg + VCamera XMP + lpex + cameralbum! footer)
  - oplus           : OPPO / 一加 / 真我 ColorOS (IMG*.jpg + OpCamera OLivePhoto v2 + Exif oplus_8388608)
  - huawei          : 华为 / 荣耀 HarmonyOS / MagicOS (LIVE_*.jpg + MotionPhoto v2 + 60B LIVE_ trailer)
  - samsung         : 三星 One UI (SAM_*.jpg + MotionPhoto v2 + SEF MotionPhoto_Data trailer)
  - apple           : 苹果 iOS Live Photo (.livp ZIP: IMG_LIVE.jpg + IMG_LIVE.mov with matching ContentIdentifier UUID)
  - gif             : 通用动态图 (.gif，电脑/微信/浏览器可直接播放动态效果)
"""
import io
import os
import re
import shutil
import struct
import subprocess
import tempfile
import time
import uuid
import zipfile

XMP_NAMESPACE = b"http://ns.adobe.com/xap/1.0/\x00"
EXIF_NAMESPACE = b"Exif\x00\x00"

LIVE_PHOTO_PROFILES = (
    ("google", "通用 Motion Photo (Google/原生安卓 MVIMG)"),
    ("vivo", "vivo / iQOO (OriginOS 单文件实况)"),
    ("oplus", "OPPO / 一加 / 真我 (ColorOS OLivePhoto)"),
    ("xiaomi", "小米 / 红米 / POCO (HyperOS/MIUI MVIMG)"),
    ("huawei", "华为 / 荣耀 (HarmonyOS/MagicOS LIVE_)"),
    ("samsung", "三星 Galaxy (One UI SEF)"),
    ("apple", "苹果 iPhone (Live Photo .livp)"),
    ("gif", "通用动态图 (.gif 电脑/微信直接动)"),
)

_PROFILE_ALIASES = {
    "auto": "google",
    "universal": "google",
    "pixel": "google",
    "android": "google",
    "oppo": "oplus",
    "oneplus": "oplus",
    "realme": "oplus",
    "iqoo": "vivo",
    "redmi": "xiaomi",
    "poco": "xiaomi",
    "honor": "huawei",
    "ios": "apple",
    "livp": "apple",
}


def normalize_live_photo_profile(profile: str = "") -> str:
    p = str(profile or "").strip().lower()
    if p in _PROFILE_ALIASES:
        return _PROFILE_ALIASES[p]
    valid = {k for k, _ in LIVE_PHOTO_PROFILES}
    return p if p in valid else "google"


def format_live_photo_filename(base_name: str, profile: str = "google") -> str:
    """按目标手机系统生成对应的规范实况文件名"""
    prof = normalize_live_photo_profile(profile)
    clean = re.sub(r'[\\/*?:"<>|]', "_", (base_name or "")).strip()
    clean = re.sub(r'\.(?:jpg|jpeg|webp|png|mp4|mov|gif|livp)$', "", clean, flags=re.I)
    clean = re.sub(r'\.MP$', "", clean, flags=re.I)
    if not clean:
        clean = f"live_{int(time.time())}"
    if prof == "vivo":
        stem = clean if clean.startswith("IMG_") else f"IMG_{clean}"
        return f"{stem}.jpg"
    if prof == "oplus":
        stem = clean if clean.startswith("IMG") else f"IMG_{clean}"
        return f"{stem}.jpg"
    if prof == "huawei":
        stem = clean if clean.startswith("LIVE_") else f"LIVE_{clean}"
        return f"{stem}.jpg"
    if prof == "samsung":
        stem = clean if clean.startswith("SAM_") else f"SAM_{clean}"
        return f"{stem}.jpg"
    if prof == "apple":
        return f"{clean}.livp"
    if prof == "gif":
        return f"{clean}.gif"
    stem = clean if clean.startswith("MVIMG_") else f"MVIMG_{clean}"
    return f"{stem}.jpg"


def build_oplus_exif_app1(tag_value: str = "oplus_8388608") -> bytes:
    """生成标准最小化 TIFF Little-Endian APP1 (Exif) 段，仅写入 UserComment 标识以兼容 ColorOS/OPPO/一加/真我 实况相册校验"""
    raw_val = b"ASCII\x00\x00\x00" + tag_value.encode("ascii", errors="ignore")
    tiff_header = b"II" + struct.pack("<HI", 42, 8)
    ifd0 = struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, 26) + struct.pack("<I", 0)
    exif_ifd = struct.pack("<H", 1) + struct.pack("<HHII", 0x9286, 7, len(raw_val), 44) + struct.pack("<I", 0)
    payload = EXIF_NAMESPACE + tiff_header + ifd0 + exif_ifd + raw_val
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def build_honor_huawei_trailer(video_len: int, duration_ms: int = 3000) -> bytes:
    """生成华为/荣耀 60 字节固定格式实况图尾部标记 (3 行 × 20 字节 ASCII 空格补齐)"""
    dur = max(100, int(duration_ms or 3000))
    line1 = b"v2_f00".ljust(20, b" ")
    line2 = f"0:{dur}".encode("ascii").ljust(20, b" ")
    line3 = f"LIVE_{max(0, int(video_len)) + 20}".encode("ascii").ljust(20, b" ")
    return line1 + line2 + line3


def build_samsung_sef_trailer(video_bytes: bytes) -> tuple:
    """生成三星 One UI SEF MotionPhoto_Data 数据块包装与 SEFH...SEFT 尾部索引，返回 (entry_prefix, sef_trailer)"""
    name = b"MotionPhoto_Data"
    entry_hdr = struct.pack("<HHI", 0, 0x0A30, len(name)) + name
    entry_size = len(entry_hdr) + len(video_bytes)
    sefh = (
        b"SEFH"
        + struct.pack("<II", 107, 1)
        + struct.pack("<HHII", 0, 0x0A30, entry_size, entry_size)
    )
    footer = struct.pack("<I", len(sefh)) + b"SEFT"
    return entry_hdr, sefh + footer


VIVO_MAGIC = bytes([0x1B, 0x2A, 0x39, 0x48, 0x57, 0x66, 0x75, 0x84, 0x93, 0xA2, 0xB3])
VIVO_MARKER = b"cameralbum!"
VIVO_EXT_PREFIX = b"vivoMediaExtInfovivo"
VIVO_FIXED_ID = "motionphoto" + ("0" * 17)  # 28 bytes


def _iter_mp4_boxes(data: bytes, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        size32 = struct.unpack_from(">I", data, pos)[0]
        btype = data[pos + 4:pos + 8]
        if any(c < 0x20 or c > 0x7E for c in btype):
            return
        size = size32
        header = 8
        if size32 == 1:
            if pos + 16 > end:
                return
            size = struct.unpack_from(">Q", data, pos + 8)[0]
            header = 16
        elif size32 == 0:
            size = end - pos
        if size < header or pos + size > end:
            return
        yield btype.decode("latin1"), pos, size, header
        pos += size


def _walk_mp4_boxes(data: bytes, offset: int, size: int, header_len: int, containers: set):
    for btype, boff, bsize, bhdr in _iter_mp4_boxes(data, offset + header_len, offset + size):
        yield btype, boff, bsize, bhdr
        if btype in containers:
            yield from _walk_mp4_boxes(data, boff, bsize, bhdr, containers)


def _get_mp4_video_dims_rot(data: bytes):
    w, h, rot = 0, 0, 0
    for btype, boff, bsize, _ in _iter_mp4_boxes(data, 0, len(data)):
        if btype != "moov":
            continue
        for tbtype, tboff, tbsize, tbhdr in _iter_mp4_boxes(data, boff + 8, boff + bsize):
            if tbtype != "trak":
                continue
            children = list(_walk_mp4_boxes(data, tboff, tbsize, tbhdr, {"mdia", "minf", "stbl"}))
            hdlr = next((x for x in children if x[0] == "hdlr"), None)
            if not hdlr:
                continue
            hbody = hdlr[1] + hdlr[3]
            if data[hbody + 8:hbody + 12] != b"vide":
                continue
            tkhd = next((x for x in children if x[0] == "tkhd"), None)
            if tkhd:
                tend = tkhd[1] + tkhd[2]
                w = struct.unpack_from(">I", data, tend - 8)[0] >> 16
                h = struct.unpack_from(">I", data, tend - 4)[0] >> 16
                mpos = tend - 8 - 36
                a, b2, c, d = struct.unpack_from(">iiii", data, mpos)
                if (a, b2, c, d) == (0, 65536, -65536, 0):
                    rot = 90
                elif (a, b2, c, d) == (-65536, 0, 0, -65536):
                    rot = 180
                elif (a, b2, c, d) == (0, -65536, 65536, 0):
                    rot = 270
            return w, h, rot
    return w, h, rot


def _get_jpeg_dims(jpeg_bytes: bytes):
    pos = 2
    n = len(jpeg_bytes)
    while pos + 4 <= n:
        if jpeg_bytes[pos] != 0xFF:
            break
        mk = jpeg_bytes[pos + 1]
        if mk in (0xDA, 0xD9):
            break
        if mk == 0xFF:
            pos += 1
            continue
        if mk in (0xD8, 0x01) or (0xD0 <= mk <= 0xD7):
            pos += 2
            continue
        slen = struct.unpack_from(">H", jpeg_bytes, pos + 2)[0]
        if slen < 2 or pos + 2 + slen > n:
            break
        if mk in (0xC0, 0xC1, 0xC2) and slen >= 7:
            h, w = struct.unpack_from(">HH", jpeg_bytes, pos + 5)
            return w, h
        pos += 2 + slen
    return 0, 0


def insert_box_into_moov(mp4_bytes: bytes, box_type: bytes, payload: bytes) -> bytes:
    """向 MP4 moov 末尾插入自定义子 box，并同步修正所有 stco/co64 chunk 偏移"""
    moov = next((x for x in _iter_mp4_boxes(mp4_bytes, 0, len(mp4_bytes)) if x[0] == "moov"), None)
    if not moov:
        return mp4_bytes
    _, moov_off, moov_size, _ = moov
    insert_at = moov_off + moov_size
    new_box = struct.pack(">I", len(payload) + 8) + box_type[:4] + payload
    delta = len(new_box)
    buf = bytearray(mp4_bytes)
    for btype, boff, _, bhdr in _walk_mp4_boxes(mp4_bytes, moov_off, moov_size, 8, {"trak", "mdia", "minf", "stbl"}):
        if btype not in ("stco", "co64"):
            continue
        body = boff + bhdr
        count = struct.unpack_from(">I", mp4_bytes, body + 4)[0]
        epos = body + 8
        if btype == "co64":
            for i in range(count):
                p = epos + i * 8
                v = struct.unpack_from(">Q", mp4_bytes, p)[0]
                if v >= insert_at:
                    struct.pack_into(">Q", buf, p, v + delta)
        else:
            for i in range(count):
                p = epos + i * 4
                v = struct.unpack_from(">I", mp4_bytes, p)[0]
                if v >= insert_at:
                    struct.pack_into(">I", buf, p, v + delta)
    struct.pack_into(">I", buf, moov_off, moov_size + delta)
    return bytes(buf[:insert_at]) + new_box + bytes(buf[insert_at:])


def build_vivo_lpex_payload(jpeg_bytes: bytes, video_bytes: bytes, pts_us: int = 0) -> bytes:
    """生成 vivo/OPPO 单文件实况必需的 lpex (LivePhotoExtension) box 载荷（逐字对齐真机验证样本）"""
    import json
    vw, vh, vrot = _get_mp4_video_dims_rot(video_bytes)
    iw, ih = _get_jpeg_dims(jpeg_bytes)
    obj = {
        "coverFramePts": int(pts_us),
        "cropRect": [0, 0, vw, vh],
        "desc": "OppoMotionVideoExt",
        "matrixCount": 0,
        "originPhotoSize": [iw, ih],
        "photoCropFactor": 1.0,
        "photoCropMatrix": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
        "photoCropRect": [0, 0, iw, ih],
        "photoEisCropFactor": [1.0, 1.0],
        "photoEisMatrix": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
        "subVideoScaleFactor": 0.5,
        "version": 1,
        "videoOrientation": vrot,
        "videoSize": [vw, vh],
    }
    return b"LivePhotoExtension" + json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def build_vivo_convert_footer(image_time: int = 0) -> bytes:
    """生成 vivo OriginOS 相册识别必需的 cameralbum! convert footer（逐字对齐 VLiveConvert/ZLivePhoto 真机验证样本）"""
    import json
    obj = {
        "com.vivo.gallery.livePhoto.otherPhone.MotionRotationOffset": 0,
        "com.android.camera.imageTime": int(image_time),
        "com.vivo.gallery.file.convert": 10004,
        "com.vivo.gallery.livePhoto.otherPhone.MotionRotationCheck": 1,
        "com.android.camera.livephoto": VIVO_FIXED_ID,
        "version": 2200,
    }
    json_bytes = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    tail = VIVO_FIXED_ID.encode("ascii") + b"\xff\xff\xff\xff" + VIVO_MAGIC
    return (
        VIVO_EXT_PREFIX
        + json_bytes
        + struct.pack(">I", len(json_bytes))
        + VIVO_MARKER
        + struct.pack(">I", len(tail) + 4)
        + tail
    )


def build_vivo_single_xmp(video_plus_footer_len: int, pts_us: int = 0) -> bytes:
    """逐字对齐真机验证可被 vivo OriginOS 相册识别为实况照片的 XMP 模板"""
    xml = (
        '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.1.0-jc003">\n'
        '  <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
        '    <rdf:Description rdf:about=""\n'
        '        xmlns:Container="http://ns.google.com/photos/1.0/container/"\n'
        '        xmlns:Item="http://ns.google.com/photos/1.0/container/item/"\n'
        '        xmlns:GCamera="http://ns.google.com/photos/1.0/camera/"\n'
        '        xmlns:VCamera="http://ns.vivo.com/photos/1.0/camera/"\n'
        '      GCamera:MotionPhoto="1"\n'
        '      GCamera:MotionPhotoVersion="1"\n'
        f'      GCamera:MotionPhotoPresentationTimestampUs="{int(pts_us)}"\n'
        '      VCamera:VMotionPhotoVersion="1"\n'
        '      VCamera:VMediaKitVersion="1.0.0.9">\n'
        '      <Container:Directory>\n'
        '        <rdf:Seq>\n'
        '          <rdf:li rdf:parseType="Resource">\n'
        '            <Container:Item\n'
        '              Item:Semantic="Primary"\n'
        '              Item:Mime="image/jpeg"/>\n'
        '          </rdf:li>\n'
        '          <rdf:li rdf:parseType="Resource">\n'
        '            <Container:Item\n'
        '              Item:Mime="video/mp4"\n'
        '              Item:Semantic="MotionPhoto"\n'
        f'              Item:Length="{int(video_plus_footer_len)}"\n'
        '              Item:Padding="0"/>\n'
        '          </rdf:li>\n'
        '        </rdf:Seq>\n'
        '      </Container:Directory>\n'
        '    </rdf:Description>\n'
        '  </rdf:RDF>\n'
        '</x:xmpmeta>'
    )
    return xml.encode("utf-8")


def build_motion_photo_xmp(
    video_len: int,
    timestamp_us: int = 0,
    profile: str = "google",
    include_micro_video=None,
    include_oplus=None,
    include_vivo=None,
) -> bytes:
    """按目标手机系统生成纯净无冲突的 Motion Photo XMP 元数据"""
    prof = normalize_live_photo_profile(profile)
    vlen = max(0, int(video_len))
    ts = max(0, int(timestamp_us))

    if include_micro_video is None:
        include_micro_video = prof in ("google", "xiaomi")
    if include_oplus is None:
        include_oplus = prof == "oplus"
    if include_vivo is None:
        include_vivo = prof == "vivo"

    oplus_ns = 'xmlns:OpCamera="http://ns.oplus.com/photos/1.0/camera/" ' if include_oplus else ""
    oplus_attrs = (
        f'OpCamera:MotionPhotoOwner="oplus" '
        f'OpCamera:OLivePhotoVersion="2" '
        f'OpCamera:VideoLength="{vlen}" '
        f'OpCamera:MotionPhotoPrimaryPresentationTimestampUs="{ts}" '
        if include_oplus else ""
    )
    vivo_ns = 'xmlns:VCamera="http://ns.vivo.com/photos/1.0/camera/" ' if include_vivo else ""
    vivo_attrs = (
        'VCamera:VMotionPhotoVersion="1" '
        'VCamera:VMotionPhotoSource="1" '
        'VCamera:VMediaKitVersion="1.0.0.5" '
        if include_vivo else ""
    )
    micro_attrs = (
        f'GCamera:MicroVideo="1" '
        f'GCamera:MicroVideoVersion="1" '
        f'GCamera:MicroVideoOffset="{vlen}" '
        f'GCamera:MicroVideoPresentationTimestampUs="{ts}"'
        if include_micro_video else ""
    )
    xml = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core 5.1.0-jc003">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        '<rdf:Description rdf:about="" '
        'xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" '
        f'{oplus_ns}'
        f'{vivo_ns}'
        'xmlns:Container="http://ns.google.com/photos/1.0/container/" '
        'xmlns:Item="http://ns.google.com/photos/1.0/container/item/" '
        'GCamera:MotionPhoto="1" '
        'GCamera:MotionPhotoVersion="1" '
        f'GCamera:MotionPhotoPresentationTimestampUs="{ts}" '
        f'{oplus_attrs}'
        f'{vivo_attrs}'
        f'{micro_attrs}>'
        '<Container:Directory>'
        '<rdf:Seq>'
        '<rdf:li rdf:parseType="Resource">'
        '<Container:Item Item:Mime="image/jpeg" Item:Semantic="Primary" Item:Length="0" Item:Padding="0"/>'
        '</rdf:li>'
        '<rdf:li rdf:parseType="Resource">'
        f'<Container:Item Item:Mime="video/mp4" Item:Semantic="MotionPhoto" Item:Length="{vlen}" Item:Padding="0"/>'
        '</rdf:li>'
        '</rdf:Seq>'
        '</Container:Directory>'
        '</rdf:Description>'
        '</rdf:RDF>'
        '</x:xmpmeta>'
        '<?xpacket end="w"?>'
    )
    return xml.encode("utf-8")


def _find_xmp_insert_pos(jpeg_bytes: bytes):
    """定位 JPEG 中符合 JFIF 规范的 APP1 XMP 插入位置（严格放在 APP0 JFIF 与已有 APP1 Exif 之后），并返回是否已有 Exif APP1"""
    n = len(jpeg_bytes)
    pos = 2
    has_exif = False
    while pos + 4 <= n:
        if jpeg_bytes[pos] != 0xFF:
            break
        marker = jpeg_bytes[pos + 1]
        if marker in (0xDA, 0xD9):
            break
        if marker == 0xFF:
            pos += 1
            continue
        if marker in (0xD8, 0x01) or (0xD0 <= marker <= 0xD7):
            pos += 2
            continue
        seg_len = struct.unpack(">H", jpeg_bytes[pos + 2:pos + 4])[0]
        seg_end = pos + 2 + seg_len
        if seg_len < 2 or seg_end > n:
            break
        if marker == 0xE0:
            pos = seg_end
            continue
        if marker == 0xE1 and jpeg_bytes[pos + 4:pos + 4 + len(EXIF_NAMESPACE)] == EXIF_NAMESPACE:
            has_exif = True
            pos = seg_end
            continue
        break
    return pos, has_exif


def _strip_existing_xmp_app1(jpeg_bytes: bytes) -> bytes:
    """移除 JPEG 头部已有的 Adobe XMP APP1 段，避免重复/冲突的元数据段"""
    if len(jpeg_bytes) < 4 or jpeg_bytes[:2] != b"\xff\xd8":
        return jpeg_bytes
    out = bytearray(jpeg_bytes[:2])
    pos = 2
    n = len(jpeg_bytes)
    while pos + 4 <= n:
        if jpeg_bytes[pos] != 0xFF:
            out.extend(jpeg_bytes[pos:])
            return bytes(out)
        marker = jpeg_bytes[pos + 1]
        if marker in (0xDA, 0xD9):
            out.extend(jpeg_bytes[pos:])
            return bytes(out)
        if marker == 0xFF:
            out.append(0xFF)
            pos += 1
            continue
        if marker in (0xD8, 0x01) or (0xD0 <= marker <= 0xD7):
            out.extend(jpeg_bytes[pos:pos + 2])
            pos += 2
            continue
        seg_len = struct.unpack(">H", jpeg_bytes[pos + 2:pos + 4])[0]
        seg_end = pos + 2 + seg_len
        if seg_len < 2 or seg_end > n:
            out.extend(jpeg_bytes[pos:])
            return bytes(out)
        is_xmp_app1 = (
            marker == 0xE1
            and jpeg_bytes[pos + 4:pos + 4 + len(XMP_NAMESPACE)] == XMP_NAMESPACE
        )
        if not is_xmp_app1:
            out.extend(jpeg_bytes[pos:seg_end])
        pos = seg_end
    out.extend(jpeg_bytes[pos:])
    return bytes(out)


def inject_xmp_into_jpeg(jpeg_bytes: bytes, xmp_xml: bytes, ensure_oplus_exif: bool = False) -> bytes:
    """在 JPEG APP0 (JFIF) 与已有 APP1 (Exif) 之后插入标准 APP1 (XMP) 段"""
    if len(jpeg_bytes) < 4 or jpeg_bytes[:2] != b"\xff\xd8":
        raise ValueError("Input image is not a valid JPEG")
    cleaned = _strip_existing_xmp_app1(jpeg_bytes)
    payload = XMP_NAMESPACE + xmp_xml
    if len(payload) + 2 > 0xFFFF:
        raise ValueError("XMP payload exceeds JPEG APP1 limit")
    app1_xmp = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    insert_pos, has_exif = _find_xmp_insert_pos(cleaned)
    extra_exif = build_oplus_exif_app1() if (ensure_oplus_exif and not has_exif) else b""
    return cleaned[:insert_pos] + extra_exif + app1_xmp + cleaned[insert_pos:]


def extract_cover_frame_from_video(video_path: str, out_jpg_path: str, ffmpeg_path: str = "") -> bool:
    """当封面下载失败时，从实况视频提取首帧作为 JPEG 封面，确保绝不退化为纯视频文件"""
    ff = ffmpeg_path or ""
    if ff and os.path.isfile(ff):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", video_path, "-frames:v", "1", "-q:v", "2", out_jpg_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=20,
                creationflags=flags,
            )
            if proc.returncode == 0 and os.path.isfile(out_jpg_path) and os.path.getsize(out_jpg_path) > 128:
                return True
        except Exception:
            pass
    try:
        import cv2
        cap = cv2.VideoCapture(video_path)
        ok, frame = cap.read()
        cap.release()
        if ok and frame is not None:
            ok_enc, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
            if ok_enc:
                with open(out_jpg_path, "wb") as f:
                    f.write(buf.tobytes())
                return True
    except Exception:
        pass
    return False


def ensure_jpeg_bytes(image_path: str, ffmpeg_path: str = "") -> bytes:
    """读取或转换任意格式封面图（WebP/PNG/BMP/HEIC/AVIF）为标准 JPEG 字节"""
    with open(image_path, "rb") as f:
        raw = f.read()
    if len(raw) >= 4 and raw[:3] == b"\xff\xd8\xff":
        return raw

    try:
        from PIL import Image
        with Image.open(image_path) as im:
            rgb = im.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=95)
            data = buf.getvalue()
            if data[:3] == b"\xff\xd8\xff":
                return data
    except Exception:
        pass

    ff = ffmpeg_path or ""
    if ff and os.path.isfile(ff):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            proc = subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", image_path, "-frames:v", "1", "-q:v", "2", "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=20,
                creationflags=flags,
            )
            if proc.returncode == 0 and proc.stdout[:3] == b"\xff\xd8\xff":
                return proc.stdout
        except Exception:
            pass

    raise ValueError(f"无法将封面图转换为 JPEG: {os.path.basename(image_path)}")


def build_motion_photo_bytes(
    jpeg_bytes: bytes,
    video_bytes: bytes,
    profile: str = "google",
    duration_ms: int = 3000,
) -> bytes:
    """按指定手机系统 profile 封装动态实况图字节流"""
    if not jpeg_bytes or jpeg_bytes[:2] != b"\xff\xd8":
        raise ValueError("Invalid JPEG bytes")
    if not video_bytes or len(video_bytes) < 64:
        raise ValueError("Invalid MP4 video bytes")
    prof = normalize_live_photo_profile(profile)
    if prof == "vivo":
        # vivo OriginOS 真机验证格式：XMP(VCamera 1.0.0.9 + Item:Length=video+footer) + MP4(moov 内嵌 lpex) + cameralbum! footer
        vid_with_lpex = video_bytes
        if b"lpex" not in video_bytes[:65536]:
            vid_with_lpex = insert_box_into_moov(video_bytes, b"lpex", build_vivo_lpex_payload(jpeg_bytes, video_bytes, pts_us=0))
        footer = build_vivo_convert_footer(image_time=0)
        xmp = build_vivo_single_xmp(len(vid_with_lpex) + len(footer), pts_us=0)
        tagged_jpeg = inject_xmp_into_jpeg(jpeg_bytes, xmp, ensure_oplus_exif=False)
        return tagged_jpeg + vid_with_lpex + footer
    xmp = build_motion_photo_xmp(len(video_bytes), profile=prof)
    tagged_jpeg = inject_xmp_into_jpeg(jpeg_bytes, xmp, ensure_oplus_exif=(prof == "oplus"))
    if prof == "huawei":
        return tagged_jpeg + video_bytes + build_honor_huawei_trailer(len(video_bytes), duration_ms=duration_ms)
    if prof == "samsung":
        entry_hdr, sef_trailer = build_samsung_sef_trailer(video_bytes)
        return tagged_jpeg + entry_hdr + video_bytes + sef_trailer
    return tagged_jpeg + video_bytes


def build_apple_livp_file(cover_path: str, video_path: str, output_livp_path: str, ffmpeg_path: str = "") -> bool:
    """封装苹果 iOS Live Photo 实况包 (.livp ZIP，内含配对 UUID 的 JPEG + MOV)"""
    tmp_dir = tempfile.mkdtemp(prefix="ss_livp_")
    try:
        content_id = str(uuid.uuid4()).upper()
        jpeg_bytes = ensure_jpeg_bytes(cover_path, ffmpeg_path=ffmpeg_path)
        xmp_xml = (
            '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" '
            'xmlns:apple="http://ns.apple.com/photos/1.0/" '
            f'apple:ContentIdentifier="{content_id}"/>'
            '</rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
        ).encode("utf-8")
        tagged_jpeg = inject_xmp_into_jpeg(jpeg_bytes, xmp_xml, ensure_oplus_exif=False)
        mov_path = os.path.join(tmp_dir, "IMG_LIVE.mov")
        remuxed = False
        if ffmpeg_path and os.path.isfile(ffmpeg_path):
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            try:
                proc = subprocess.run(
                    [
                        ffmpeg_path, "-hide_banner", "-loglevel", "error", "-y",
                        "-i", video_path, "-c", "copy", "-movflags", "+faststart+use_metadata_tags",
                        "-metadata", f"com.apple.quicktime.content.identifier={content_id}",
                        "-f", "mov", mov_path,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    timeout=30,
                    creationflags=flags,
                )
                remuxed = proc.returncode == 0 and os.path.isfile(mov_path) and os.path.getsize(mov_path) > 128
            except Exception:
                remuxed = False
        if not remuxed:
            shutil.copy2(video_path, mov_path)
        os.makedirs(os.path.dirname(os.path.abspath(output_livp_path)), exist_ok=True)
        with zipfile.ZipFile(output_livp_path, "w", compression=zipfile.ZIP_STORED) as zf:
            zf.writestr("IMG_LIVE.jpg", tagged_jpeg)
            zf.write(mov_path, "IMG_LIVE.mov")
        return os.path.isfile(output_livp_path) and os.path.getsize(output_livp_path) > len(tagged_jpeg)
    except Exception:
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def convert_mp4_to_gif(video_path: str, output_gif_path: str, ffmpeg_path: str = "", fps: int = 12, max_width: int = 720) -> bool:
    """将实况视频转为高画质通用动态 GIF（电脑/微信/浏览器直接播放动效）"""
    ff = ffmpeg_path or ""
    if ff and os.path.isfile(ff):
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        vf = f"fps={max(6, min(20, int(fps)))},scale='min({int(max_width)},iw)':-1:flags=lanczos,split[s0][s1];[s0]palettegen=max_colors=128[p];[s1][p]paletteuse=dither=bayer"
        try:
            os.makedirs(os.path.dirname(os.path.abspath(output_gif_path)), exist_ok=True)
            proc = subprocess.run(
                [ff, "-hide_banner", "-loglevel", "error", "-y", "-i", video_path, "-vf", vf, "-loop", "0", output_gif_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=90,
                creationflags=flags,
            )
            if proc.returncode == 0 and os.path.isfile(output_gif_path) and os.path.getsize(output_gif_path) > 256:
                return True
        except Exception:
            pass
    # Pillow + OpenCV 兜底生成动态 GIF
    try:
        import cv2
        from PIL import Image
        cap = cv2.VideoCapture(video_path)
        src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
        step = max(1, int(round(src_fps / max(6, fps))))
        frames = []
        idx = 0
        while len(frames) < 60:
            ok, fr = cap.read()
            if not ok:
                break
            if idx % step == 0:
                h, w = fr.shape[:2]
                if w > max_width:
                    fr = cv2.resize(fr, (max_width, int(h * max_width / w)))
                rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
                frames.append(Image.fromarray(rgb))
            idx += 1
        cap.release()
        if len(frames) >= 2:
            os.makedirs(os.path.dirname(os.path.abspath(output_gif_path)), exist_ok=True)
            frames[0].save(
                output_gif_path,
                save_all=True,
                append_images=frames[1:],
                duration=int(1000 / max(6, fps)),
                loop=0,
                optimize=True,
            )
            return os.path.isfile(output_gif_path) and os.path.getsize(output_gif_path) > 256
    except Exception:
        pass
    return False


def mux_motion_photo_file(
    cover_path: str,
    video_path: str,
    output_path: str,
    ffmpeg_path: str = "",
    profile: str = "google",
    duration_ms: int = 3000,
) -> bool:
    """将本地封面图与 MP4 按目标手机系统封装为对应的动态实况图文件"""
    prof = normalize_live_photo_profile(profile)
    if prof == "gif":
        return convert_mp4_to_gif(video_path, output_path, ffmpeg_path=ffmpeg_path)
    if prof == "apple":
        return build_apple_livp_file(cover_path, video_path, output_path, ffmpeg_path=ffmpeg_path)
    try:
        jpeg_bytes = ensure_jpeg_bytes(cover_path, ffmpeg_path=ffmpeg_path)
        with open(video_path, "rb") as vf:
            video_bytes = vf.read()
        merged = build_motion_photo_bytes(jpeg_bytes, video_bytes, profile=prof, duration_ms=duration_ms)
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "wb") as out_f:
            out_f.write(merged)
        return os.path.isfile(output_path) and os.path.getsize(output_path) > len(video_bytes)
    except Exception:
        return False


def sanitize_js_json_literals(raw_obj_str: str) -> str:
    """安全将 JS 对象字面量中的裸 undefined / NaN / Infinity 替换为 JSON 合法的 null"""
    out = []
    in_str = False
    esc = False
    i = 0
    n = len(raw_obj_str)
    while i < n:
        ch = raw_obj_str[i]
        if esc:
            out.append(ch)
            esc = False
            i += 1
            continue
        if ch == "\\" and in_str:
            out.append(ch)
            esc = True
            i += 1
            continue
        if ch == '"':
            in_str = not in_str
            out.append(ch)
            i += 1
            continue
        if not in_str:
            matched = False
            for tok in ("undefined", "NaN", "Infinity"):
                if raw_obj_str.startswith(tok, i):
                    prev_ok = (i == 0) or (not (raw_obj_str[i - 1].isalnum() or raw_obj_str[i - 1] == "_"))
                    end_pos = i + len(tok)
                    next_ok = (end_pos >= n) or (not (raw_obj_str[end_pos].isalnum() or raw_obj_str[end_pos] == "_"))
                    if prev_ok and next_ok:
                        out.append("null")
                        i = end_pos
                        matched = True
                        break
            if matched:
                continue
        out.append(ch)
        i += 1
    return "".join(out)
