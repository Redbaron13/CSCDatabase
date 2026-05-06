from pathlib import Path

import fitz


FIXTURE_DIR = Path(__file__).resolve().parent
TEXT_FIXTURE_DIR = FIXTURE_DIR / "text"
PDF_FIXTURE_DIR = FIXTURE_DIR / "pdf"


def _write_pdf(text_name, pdf_name):
    PDF_FIXTURE_DIR.mkdir(parents=True, exist_ok=True)

    text = (TEXT_FIXTURE_DIR / text_name).read_text(encoding="utf-8")
    pdf_path = PDF_FIXTURE_DIR / pdf_name

    if pdf_path.exists():
        return pdf_path

    doc = fitz.open()
    page = doc.new_page()

    page.insert_textbox(
        fitz.Rect(36, 36, 560, 800),
        text,
        fontsize=10,
        fontname="helv",
        align=0,
    )

    doc.save(pdf_path)
    doc.close()
    return pdf_path


def build_fixture_pdfs():
    outputs = []
    outputs.append(_write_pdf("major_discipline_case.txt", "major_discipline_case.pdf"))
    outputs.append(_write_pdf("chair_decision_case.txt", "chair_decision_case.pdf"))
    return outputs


if __name__ == "__main__":
    for path in build_fixture_pdfs():
        print(path)
