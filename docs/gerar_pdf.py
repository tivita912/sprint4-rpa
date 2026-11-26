"""
Converte docs/RELATORIO_SPRINT4.md em HTML e PDF (mesmo processo da Sprint 3).

  1. Markdown -> HTML com a biblioteca markdown (tabelas, blocos de codigo e imagens);
  2. HTML -> PDF com o Edge ou Chrome em modo headless, se encontrar um deles.
     Se nao tiver navegador, gera so o HTML (da pra imprimir em PDF pelo navegador).

Formatacao no padrao das entregas anteriores: Arial 11, espacamento 1,5, recuo de paragrafo,
texto justificado, margens de 3 cm (superior e esquerda) e 2 cm (inferior e direita),
titulo em azul e secoes em preto, como nos relatorios das Sprints 1 e 2.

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
@page { size: A4; margin: 3cm 2cm 2cm 3cm; }
* { box-sizing: border-box; }
body { font-family: Arial, Helvetica, sans-serif; font-size: 11pt; line-height: 1.5; color: #000; margin: 0; }
h1 { font-size: 16pt; color: #3c78d8; text-align: center; margin: 0 0 28px; }
h2 { font-size: 13pt; margin: 22px 0 6px; page-break-after: avoid; }
h3 { font-size: 11pt; margin: 14px 0 4px; page-break-after: avoid; }
p { text-align: justify; text-indent: 1.25cm; margin: 0 0 8px; }
p.integrantes { text-indent: 0; text-align: left; line-height: 1.4; margin-bottom: 26px; }
p.semrecuo { text-indent: 0; text-align: left; }
p.legenda { text-indent: 0; text-align: center; font-size: 9.5pt; line-height: 1.3; margin: 2px 0 14px; }
p:has(> img) { text-indent: 0; text-align: center; margin: 10px 0 0; }
code { font-family: inherit; font-size: inherit; }
table { border-collapse: collapse; width: 99.6%; margin: 8px 0 14px; font-size: 9.5pt; line-height: 1.3; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #9e9e9e; padding: 3px 6px; vertical-align: top; text-align: left; overflow-wrap: break-word; }
th { background: #efefef; }
pre { font-family: "Courier New", Courier, monospace; font-size: 7.6pt; line-height: 1.2; margin: 6px 0 12px;
      background: none; border: none; padding: 0; white-space: pre; page-break-inside: avoid; }
pre code { font-family: inherit; }
img { display: inline-block; max-width: 100%; }
a { color: inherit; text-decoration: none; }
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
                              extensions=["tables", "fenced_code", "sane_lists", "attr_list"])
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
