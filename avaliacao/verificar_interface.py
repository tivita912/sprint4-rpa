"""
Verificacao automatica da interface no navegador (Sprint 4, opcional).

Abre interface-web/index.html em um Chrome/Chromium sem janela (Playwright) e
confere: os tres cards aparecem; a busca por TAG filtra cards, planta e tabelas;
o filtro continua depois da recarga automatica de 5 s; clicar no motor da
planta seleciona a TAG; uma TAG inexistente mostra a mensagem de vazio; os
cards de sensor usam a cor do nivel (vibracao em zona D aparece como critico);
nenhum erro de JavaScript.

Pre-requisitos: rodar o pipeline antes (gera interface-web/dados.js) e
    pip install playwright && python -m playwright install chromium
Uso:
    python avaliacao/verificar_interface.py [--chrome CAMINHO_DO_EXECUTAVEL] [--capturas]
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "interface-web" / "index.html"
IMG = ROOT / "docs" / "img"


async def verificar(chrome: str | None, capturas: bool) -> dict:
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        kw = {"executable_path": chrome} if chrome else {}
        navegador = await p.chromium.launch(args=["--no-sandbox"], **kw)
        pg = await navegador.new_page(viewport={"width": 1440, "height": 1000})
        erros = []
        pg.on("pageerror", lambda e: erros.append(str(e)))
        await pg.goto(INDEX.as_uri())
        await pg.wait_for_timeout(1500)
        r = {"cards_sem_filtro": await pg.locator("article.card").count()}
        if capturas:
            await pg.screenshot(path=str(IMG / "interface_final.png"))
        cor_vib = await pg.evaluate("""() => {
            const card = [...document.querySelectorAll('article.card')].find(c => c.querySelector('h3').textContent === 'MOTOR-002');
            const s = [...card.querySelectorAll('.sensor')].find(x => x.querySelector('.k').textContent === 'vibracao');
            return s.querySelector('.v').style.color; }""")
        r["cor_vibracao_motor_002"] = cor_vib
        await pg.fill("#busca", "motor-002")
        await pg.wait_for_timeout(400)
        r["cards_filtrados"] = await pg.locator("article.card").count()
        r["motores_apagados_na_planta"] = await pg.locator("g.motor.apagado").count()
        r["tags_na_tabela_de_eventos"] = sorted(set(await pg.locator("#eventos tbody td:nth-child(2)").all_inner_texts()))
        if capturas:
            await pg.screenshot(path=str(IMG / "busca_tag.png"))
        await pg.wait_for_timeout(5600)                      # recarga automatica do dados.js
        r["cards_filtrados_apos_recarga"] = await pg.locator("article.card").count()
        await pg.fill("#busca", "")
        await pg.dispatch_event("#busca", "input")
        await pg.locator('g.motor[data-tag="MOTOR-001"]').click()
        await pg.wait_for_timeout(300)
        r["clique_na_planta"] = [await pg.input_value("#busca"), await pg.locator("article.card").count()]
        await pg.fill("#busca", "XYZ")
        await pg.dispatch_event("#busca", "input")
        await pg.wait_for_timeout(300)
        r["tag_inexistente"] = await pg.locator("#cards .empty").inner_text()
        r["erros_javascript"] = erros
        await navegador.close()
    esperado = {"cards_sem_filtro": 3, "cor_vibracao_motor_002": "var(--critico)", "cards_filtrados": 1,
                "motores_apagados_na_planta": 2, "tags_na_tabela_de_eventos": ["MOTOR-002"],
                "cards_filtrados_apos_recarga": 1, "clique_na_planta": ["MOTOR-001", 1], "erros_javascript": []}
    r["aprovado"] = all(r[k] == v for k, v in esperado.items()) and "Nenhum ativo" in r["tag_inexistente"]
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Verifica a interface no navegador")
    ap.add_argument("--chrome", help="executável do Chrome/Chromium (padrão: o do Playwright)")
    ap.add_argument("--capturas", action="store_true", help="salva as capturas em docs/img/")
    args = ap.parse_args(argv)
    if not (ROOT / "interface-web" / "dados.js").exists():
        print("interface-web/dados.js não existe: rode antes  python executar_pipeline.py --offline")
        return 2
    r = asyncio.run(verificar(args.chrome, args.capturas))
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r["aprovado"] else 1


if __name__ == "__main__":
    sys.exit(main())
