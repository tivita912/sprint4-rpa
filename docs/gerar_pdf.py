"""
Converte docs/RELATORIO_SPRINT4.md em HTML e PDF (mesmo processo da Sprint 3).

  1. Markdown -> HTML com a biblioteca markdown (tabelas, blocos de codigo e imagens);
  2. HTML -> PDF com o Edge ou Chrome em modo headless, se encontrar um deles.
     Se nao tiver navegador, gera so o HTML (da pra imprimir em PDF pelo navegador).

Formatacao no padrao das entregas anteriores e da ABNT: Arial 12, espacamento 1,5,
texto justificado, margens de 3 cm (superior e esquerda) e 2 cm (inferior e direita),
titulos em preto e numero da pagina no rodape.

Uso:
    python docs/gerar_pdf.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
MD = DOCS / "RELATORIO_SPRINT4.md"
HTML = DOCS / "RELATORIO_SPRINT4.html"
PDF = DOCS / "RELATORIO_SPRINT4.pdf"

CSS = """
@page { size: A4; margin: 3cm 2cm 2cm 3cm;
        @bottom-right { content: counter(page); font-family: Arial, Helvetica, sans-serif; font-size: 10pt; } }
* { box-sizing: border-box; }
body { font-family: Arial, Helvetica, sans-serif; font-size: 12pt; line-height: 1.5; color: #000; margin: 0; }
h1 { font-size: 16pt; text-align: center; margin: 0 0 4px; }
h1 + p { text-align: center; margin-top: 0; }
h2 { font-size: 13pt; margin: 22px 0 8px; page-break-after: avoid; }
h3 { font-size: 12pt; margin: 16px 0 6px; page-break-after: avoid; }
p { text-align: justify; margin: 0 0 10px; }
ul { margin: 0 0 10px; }
table { border-collapse: collapse; width: 99.6%; margin: 8px 0 14px; font-size: 9.5pt; line-height: 1.3;
        page-break-inside: auto; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #777; padding: 4px 6px; vertical-align: top; text-align: left; }
th { background: #e9e9e9; }
code { font-family: Consolas, "Courier New", monospace; font-size: 9.5pt; }
td code, th code { font-size: 8.3pt; overflow-wrap: anywhere; word-break: break-word; }
pre { border: 1px solid #ccc; background: #f7f7f7; padding: 8px; font-size: 7.6pt; line-height: 1.25;
      white-space: pre; overflow: hidden; page-break-inside: avoid; }
pre code { font-size: inherit; }
img { display: block; max-width: 100%; margin: 10px auto 4px; border: 1px solid #ccc; }
p:has(> img) { text-align: center; margin-bottom: 0; }
p:has(> em:only-child) { text-align: center; font-size: 10pt; line-height: 1.3; margin-bottom: 14px; }
a { color: #000; }
"""

NAVEGADORES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "msedge", "google-chrome", "chromium", "chromium-browser",
]


def md_para_html() -> Path:
    try:
        import markdown
    except ImportError:
        sys.exit("Instale a dependência: pip install markdown")
    corpo = markdown.markdown(MD.read_text(encoding="utf-8"),
                              extensions=["tables", "fenced_code", "sane_lists"])
    HTML.write_text(f"<!DOCTYPE html><html lang='pt-BR'><head><meta charset='utf-8'>"
                    f"<title>Relatório Sprint 4 - RPA</title><style>{CSS}</style></head>"
                    f"<body>{corpo}</body></html>", encoding="utf-8")
    return HTML


def html_para_pdf() -> Path | None:
    for cand in NAVEGADORES:
        exe = cand if Path(cand).exists() else shutil.which(cand)
        if not exe:
            continue
        cmd = [exe, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
               f"--print-to-pdf={PDF}", HTML.resolve().as_uri()]
        try:
            subprocess.run(cmd, check=True, timeout=120, capture_output=True)
            if PDF.exists():
                return PDF
        except (subprocess.SubprocessError, OSError) as e:
            print(f"Falha com {exe}: {e}")
    return None


if __name__ == "__main__":
    print(f"HTML gerado: {md_para_html()}")
    pdf = html_para_pdf()
    print(f"PDF gerado: {pdf}" if pdf else "Nenhum navegador headless encontrado. Abra o HTML e imprima em PDF.")
