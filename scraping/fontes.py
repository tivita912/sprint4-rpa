"""
Catalogo das fontes web que o robo de scraping navega.

Cada fonte tem id, nome, URL, o parser que trata ela (em parsers.py) e pra que
o dado e usado. Pra adicionar uma fonte nova basta incluir um item aqui e uma
funcao em parsers.py; o robo (scraper.py) nao muda.
"""

FONTES = [
    {
        "id": "classes_isolamento",
        "nome": "Classes térmicas de isolamento (IEC 60085 / NEMA)",
        "url": "https://en.wikipedia.org/wiki/Insulation_system",
        "parser": "parse_classes_isolamento",
        "uso": "Limite de temperatura do enrolamento a partir da classe de isolamento "
               "lida na placa (ex.: Classe F -> 155 °C).",
    },
    {
        "id": "codigo_ip",
        "nome": "Grau de proteção IP (IEC 60529)",
        "url": "https://en.wikipedia.org/wiki/IP_code",
        "parser": "parse_codigo_ip",
        "uso": "Significado do grau de proteção da placa (ex.: IP55), usado como contexto "
               "nas sugestões de manutenção (poeira / jato d'água).",
    },
    {
        "id": "eficiencia_ie3",
        "nome": "Rendimento mínimo IE3 por potência e polos (IEC 60034-30)",
        "url": "https://en.wikipedia.org/wiki/Premium_efficiency",
        "parser": "parse_eficiencia_ie3",
        "uso": "Curva de eficiência nominal: compara o rendimento da placa com o "
               "mínimo IE3 para a potência/polos do motor.",
    },
    {
        "id": "iso10816_vibracao",
        "nome": "Severidade de vibração ISO 10816-1 (zonas A/B/C/D por classe)",
        "url": "https://www.toolgrit.com/tools/vibration-severity-checker",
        "parser": "parse_iso10816",
        "uso": "Limites de vibração (mm/s RMS) para a classe do motor: zona C = alerta, "
               "zona D = crítico.",
    },
    {
        "id": "guia_troubleshooting",
        "nome": "Guia de troubleshooting de motores de indução",
        "url": "https://www.greentec-corp.com/induction-motor-troubleshooting/",
        "parser": "parse_troubleshooting",
        "uso": "Sintoma -> causa provável -> ação, usado para sugerir as ações iniciais "
               "de manutenção quando um alerta é gerado.",
    },
]

FONTES_POR_ID = {f["id"]: f for f in FONTES}
