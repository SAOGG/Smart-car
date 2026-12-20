"""Check full-frame sensor registers and software-side view cropping."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding='gbk')


def table_registers(source, name):
    match = re.search(
        r"static const uint16\s+" + name + r"\[\]\[2\]\s*=\s*\{(.*?)\n\};",
        source, re.S)
    if not match:
        raise AssertionError('missing register table ' + name)
    return {
        int(address, 16): expression.strip()
        for address, expression in re.findall(
            r"\{(0x[0-9A-Fa-f]+),\s*([^}]+)\}", match.group(1))
    }


def main():
    header = read('Lib/cam/Include/ov5640.h')
    source = read('Lib/cam/Source/ov5640.c')
    image = read('Code/image.c')
    assert 'OV5640_CROP_' not in header and 'OV5640_CROP_' not in source

    expected = {
        0x3800: '0x00', 0x3801: '0x00',
        0x3802: '0x00', 0x3803: '0x00',
        0x3804: '0x0A', 0x3805: '0x3F',
        0x3806: '0x06', 0x3807: '0xA9',
        0x3808: '0x05', 0x3809: '0x00',
        0x380A: '0x02', 0x380B: '0xD0',
    }
    for name in ('ov5640_yuv422_reg', 'ov5640_rgb565_reg'):
        regs = table_registers(source, name)
        for address, value in expected.items():
            assert regs.get(address) == value, (name, hex(address), regs.get(address))

    remap = image.index('gray = CameraUndistort_Frame(image, width, height);')
    crop = image.index('Image_CropAndScaleGray8((uint8_t *)gray, width, height);')
    threshold = image.index('OtsuThreshold(gray, width, height);')
    assert remap < crop < threshold
    assert '((uint32_t)width * 3U) / 4U' in image
    assert '((uint32_t)height * 3U) / 4U' in image
    print('PASS full-frame OV5640 window and post-undistortion software 3/4 crop')


if __name__ == '__main__':
    main()
