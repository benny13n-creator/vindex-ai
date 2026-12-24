"""Bounded office memorandum data. No external templates/resources."""
import base64,binascii,io
from pydantic import BaseModel,ConfigDict,Field,ValidationError
from PIL import Image
from fastapi import HTTPException
class Memorandum(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    naziv:str=Field(min_length=1,max_length=200)
    adresa:str=Field(min_length=1,max_length=300)
    kontakt:str=Field(min_length=1,max_length=300)
    podnozje:str=Field(min_length=1,max_length=300)
    logo_png_b64:str=Field(min_length=1,max_length=350000)
def validate(value):
    try:
        memo=Memorandum.model_validate(value).model_dump()
        raw=base64.b64decode(memo['logo_png_b64'],validate=True)
        if len(raw)>262144:raise ValueError('logo size')
        with Image.open(io.BytesIO(raw),formats=('PNG',)) as image:
            if image.format!='PNG' or max(image.size)>1024 or min(image.size)<1:raise ValueError('logo type/size')
            image.verify()
        return memo,raw
    except (ValidationError,ValueError,TypeError,binascii.Error,OSError,Image.DecompressionBombError):
        raise HTTPException(409,'Memorandum nije potpun ili bezbedno potvrđen. Proverite podatke kancelarije i lokalni PNG logo.') from None
def apply(doc,value):
    from docx.shared import Cm,Pt
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    memo,logo=validate(value)
    section=doc.sections[0];section.page_width=Cm(21);section.page_height=Cm(29.7)
    p=section.header.paragraphs[0];p.add_run().add_picture(io.BytesIO(logo),width=Cm(2.4))
    run=p.add_run('  '+memo['naziv']);run.bold=True;run.font.size=Pt(13)
    section.header.add_paragraph(memo['adresa']+' | '+memo['kontakt'])
    p=section.footer.paragraphs[0];p.add_run(memo['podnozje']+' · ')
    field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');p._p.append(field)
