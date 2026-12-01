from copy import deepcopy
from datetime import timedelta
import json

from app.config import BASE_DIR
from app.domain import today


def school_transcript_pdf():
    data = bytearray(b"%PDF-1.4\n%\x80\x81\x82\x83\n")
    objects = (
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
    )
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(b"xref\n0 4\n0000000000 65535 f \n")
    for offset in offsets:
        data.extend(f"{offset:010d} 00000 n \n".encode())
    data.extend(f"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(data)


def opportunity():
    item = json.loads((BASE_DIR / "seed.json").read_text(encoding="utf-8"))[0]
    return {**deepcopy(item), "data_limite": (today() + timedelta(days=90)).isoformat()}


def complete_profile(**changes):
    return {"nome": "Estudante", "nivel": "graduação", "i3": 8.0, "creditos": 58,
            "creditos_concluidos": None, "creditos_totais": None,
            "idiomas": {"Inglês": "B2"}, "experiencias": [], "disciplinas": [],
            "documentos": {"historico_escolar": "historico-escolar.pdf"}, **changes}

