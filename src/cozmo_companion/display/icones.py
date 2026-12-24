"""Pictogramas animados, sem texto ou dados da mensagem."""
from functools import lru_cache
from PIL import Image, ImageDraw
from pycozmo import image_encoder, protocol_encoder


def tipo_icone(*campos):
    s = " ".join(c for c in campos if isinstance(c, str)).lower()
    for tipo, termos in (
        ("telefone", ("whatsapp", "kdeconnect")),
        ("aviao", ("telegram",)),
        ("equipe", ("teams", "slack", "discord")),
        ("email", ("mail", "outlook", "thunderbird", "evolution")),
        ("musica", ("spotify", "music", "player")),
        ("arquivo", ("dolphin", "download", "transfer")),
        ("mensagem", ("chat", "signal", "messag", "element")),
    ):
        if any(termo in s for termo in termos):
            return tipo
    return "sino"


@lru_cache(maxsize=8)
def quadros_icone(tipo):
    frames = []
    for y in (4, 7, 4):
        im = Image.new("1", (128, 32))
        d = ImageDraw.Draw(im)
        if tipo == "telefone":
            d.ellipse((53,y,74,y+21), outline=1, width=2)
            d.line([(57,y+18),(53,y+22),(61,y+20)], fill=1, width=2)
            d.line([(59,y+6),(59,y+10),(64,y+15),(69,y+15)], fill=1, width=3)
        elif tipo == "aviao":
            d.polygon([(48,y+8),(80,y),(69,y+22),(62,y+14)], outline=1, width=2)
            d.line([(62,y+14),(78,y+2)], fill=1, width=2)
        elif tipo == "email":
            d.rectangle((49,y+3,79,y+21), outline=1, width=2)
            d.line([(50,y+4),(64,y+15),(78,y+4)], fill=1, width=2)
        elif tipo == "equipe":
            for x, dx, dy in ((60,8,0),(50,6,5),(72,6,5)):
                d.ellipse((x,y+dy,x+dx,y+dy+dx),fill=1)
            for x, w, h in ((57,14,13),(48,10,16),(70,10,16)):
                d.rounded_rectangle((x,y+h-4,x+w,y+22),3,fill=1)
        elif tipo == "musica":
            d.ellipse((52,y+15,63,y+23), fill=1)
            d.line([(62,y+18),(62,y+2),(75,y+6),(75,y+10)], fill=1, width=3)
        elif tipo == "arquivo":
            d.polygon([(48,y+3),(60,y+3),(64,y+7),(80,y+7),(80,y+22),(48,y+22)], outline=1,width=2)
        elif tipo == "mensagem":
            d.rounded_rectangle((48,y+1,79,y+17),4,outline=1,width=2)
            d.line([(54,y+17),(54,y+22),(62,y+17)], fill=1,width=2)
            for x in (57,64,71):
                d.ellipse((x-1,y+8,x+1,y+10),fill=1)
        else:
            d.rounded_rectangle((56,y+1,72,y+17),5,outline=1,width=2)
            d.line([(55,y+17),(73,y+17)],fill=1,width=2)
            d.ellipse((61,y+19,67,y+23),fill=1)
        frames.append(protocol_encoder.DisplayImage(image=bytes(image_encoder.ImageEncoder(im).encode())))
    return tuple(frames)
