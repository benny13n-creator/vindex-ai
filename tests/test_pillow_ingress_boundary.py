"""Real Pillow decoder admission; no provider, native arithmetic or real data."""
import base64
import io

import pytest
from fastapi import HTTPException
from PIL import Image

from shared.office_memorandum import validate


def memo(raw):
    return {'naziv':'SYNTHETIC OFFICE','adresa':'SYNTHETIC ADDRESS',
            'kontakt':'synthetic@example.invalid','podnozje':'SYNTHETIC REVIEW',
            'logo_png_b64':base64.b64encode(raw).decode('ascii')}


def image_bytes(fmt,mode='RGB',size=(16,8)):
    out=io.BytesIO()
    Image.new(mode,size).save(out,format=fmt)
    return out.getvalue()


@pytest.mark.parametrize('fmt,plugin,cls',[
    ('TIFF','TiffImagePlugin','TiffImageFile'),
    ('JPEG','JpegImagePlugin','JpegImageFile'),
    ('WEBP','WebPImagePlugin','WebPImageFile'),
    ('BMP','BmpImagePlugin','BmpImageFile'),
])
def test_logo_rejects_other_format_before_its_decoder(monkeypatch,fmt,plugin,cls):
    # The input is a real benign image. Rejection after entering its decoder
    # is too late for the PNG-only admission contract.
    import importlib
    raw=image_bytes(fmt,'I' if fmt=='TIFF' else 'RGB')
    factory=getattr(importlib.import_module('PIL.'+plugin),cls)
    original=factory._open
    entered=[]
    def observed(self,*args,**kwargs):
        entered.append(fmt)
        return original(self,*args,**kwargs)
    monkeypatch.setattr(factory,'_open',observed)
    with pytest.raises(HTTPException) as error:
        validate(memo(raw))
    assert error.value.status_code==409
    assert entered==[], 'PNG-only logo admitted a foreign decoder'


@pytest.mark.parametrize('mode',['RGB','RGBA','L','P'])
def test_valid_png_logo_preserves_original_bytes(mode):
    raw=image_bytes('PNG',mode)
    parsed,saved=validate(memo(raw))
    assert saved==raw
    assert parsed==memo(raw)


@pytest.mark.parametrize('raw',[b'',b'not an image',b'\x89PNG\r\n\x1a\ntruncated'])
def test_invalid_logo_has_controlled_rejection(raw):
    with pytest.raises(HTTPException) as error:
        validate(memo(raw))
    assert error.value.status_code==409


def test_logo_size_bound_preserved():
    with pytest.raises(HTTPException) as error:
        validate(memo(image_bytes('PNG',size=(1025,1))))
    assert error.value.status_code==409
