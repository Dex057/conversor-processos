"""Converte os autos (PDF) em até N arquivos Markdown, com índice e prompts sugeridos. Tudo local.

Uso sem janela: python motor.py <pdf> [máximo de arquivos]
"""
import ctypes
import html
import json
import math
import os
import re
import shutil
import sys
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import leitor

PAGINAS_POR_ARQUIVO = 300  # processo pequeno não precisa usar todos os arquivos permitidos
DOC_GIGANTE = 700  # só um documento maior que isto pode ser cortado ao meio
GB_POR_PROCESSO = 0.6  # medido: 0,35 GB, mais o Tesseract e folga
PASTA_ENVIO = "arquivos_para_enviar"
PROMPTS = Path(__file__).with_name("prompts")
if getattr(sys, "frozen", False):  # no executável, a biblioteca editável fica nos dados do usuário
    _editaveis = Path(os.environ["APPDATA"]) / "Conversor de Processos" / "prompts"
    if not _editaveis.exists():
        shutil.copytree(PROMPTS, _editaveis)
    PROMPTS = _editaveis


class Cancelado(Exception):
    pass


# ---------- leitura da capa e dos documentos do PJe ----------

def ler_capa(textos):
    """Dados do processo na 1ª página; campos vazios se o PDF não for do PJe."""
    capa = textos[0]
    campo = lambda nome: (re.search(rf"^{nome} *: *(.+)$", capa, re.M) or [None, ""])[1].strip()
    if "PJe" not in capa or not campo("Número"):
        m = re.search(r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}", "\n".join(textos[:3]))
        return {"pje": False, "numero": m[0] if m else "", "classe": "", "orgao": "", "partes": []}
    bloco = "\n".join(textos[:12]).partition("\nPartes\n")[2]
    bloco = re.split(r"\n(?:Expedientes|Documentos)\n", bloco)[0].replace("Outros participantes", "")
    partes = []
    for linha in bloco.splitlines():
        for nome, papel in re.findall(r"(.+?) \(([A-ZÀ-Ú ]{4,})\)(?: |$)", linha):
            if papel not in ("ADVOGADO", "ADVOGADA", "PROCURADOR", "PROCURADORA"):
                partes.append(f"{nome.strip()} ({papel.lower()})")
    return {"pje": True, "numero": campo("Número"), "classe": campo("Classe"), "orgao": campo("Órgão julgador"),
            "partes": list(dict.fromkeys(partes))}


def ler_documentos(textos):
    """Documentos na ordem do PDF: id, data, nome, ini, fim (páginas a partir de 1) e se está ausente."""
    trechos = []
    for i, t in enumerate(textos, 1):
        ids = re.findall(r"Num\. (\d+) - P.g\. (\d+)", t)
        if not ids:
            continue
        if trechos and trechos[-1]["id"] == ids[-1][0]:  # o último rodapé é o dos próprios autos
            trechos[-1]["fim"] = i
        else:
            trechos.append({"id": ids[-1][0], "data": "", "nome": "", "ini": i, "fim": i, "ausente": False,
                            "pag_ini": int(ids[-1][1])})
    if not trechos:
        return []
    lista = "\n".join(textos[: trechos[0]["ini"] - 1])
    itens = re.findall(
        r"^(\d{7,12}) *\n(\d\d/\d\d/\d{4})\s+(\d\d:\d\d) *\n(.*?)(?=^\d{7,12} *\n\d\d/\d\d/\d{4}\s|^Documentos *\n|\Z)",
        lista, re.S | re.M)
    nomes = {}
    for id_, data, hora, resto in itens:
        nome = re.sub(r"\s+", " ", re.sub(r"^Sem movimento\n", "", resto)).strip().replace("|", "/")
        nome = re.sub(r"^(.+) \1$", r"\1", nome)  # "Petição Inicial Petição Inicial"
        nomes[id_] = (f"{data} {hora}", nome)
    for d in trechos:
        d["data"], d["nome"] = nomes.get(d["id"], ("", "(sem nome na capa)"))
        t = textos[d["ini"] - 1]
        d["ausente"] = d["ini"] == d["fim"] and "motivo técnico" in t and "compilação" in t
    achados = {d["id"] for d in trechos}
    for id_, (data, nome) in nomes.items():  # listado na capa, mas sem nenhuma página
        if id_ not in achados:
            trechos.append({"id": id_, "data": data, "nome": nome, "ini": 0, "fim": 0, "ausente": True})
    return trechos


def dividir(total, docs, maximo):
    """[(ini, fim)] com no máximo `maximo` partes equilibradas, cortando só entre documentos."""
    inicios = sorted({1} | {d["ini"] for d in docs if d["ini"]})
    blocos = []
    for a, b in zip(inicios, inicios[1:] + [total + 1]):
        n = b - a
        passo = math.ceil(n / math.ceil(n / PAGINAS_POR_ARQUIVO)) if n > DOC_GIGANTE or not docs else n
        blocos += [(x, min(x + passo, b) - 1) for x in range(a, b, passo)]
    alvo = min(maximo, math.ceil(total / PAGINAS_POR_ARQUIVO))

    def juntar(limite):
        partes = []
        for a, b in blocos:
            if partes and b - partes[-1][0] + 1 <= limite:
                partes[-1] = (partes[-1][0], b)
            else:
                partes.append((a, b))
        return partes

    baixo, alto = max(b - a + 1 for a, b in blocos), total
    while baixo < alto:  # menor tamanho máximo que cabe no número de partes
        meio = (baixo + alto) // 2
        baixo, alto = (baixo, meio) if len(juntar(meio)) <= alvo else (meio + 1, alto)
    return juntar(baixo)


# ---------- prompts ----------

def faixas(paginas):
    saida = []
    for p in sorted(paginas):
        if saida and saida[-1][1] == p - 1:
            saida[-1][1] = p
        else:
            saida.append([p, p])
    return [str(a) if a == b else f"{a} a {b}" for a, b in saida]


def prompt_base(r):
    capa, n = r["capa"], len(r["arquivos"])
    conteudo = f"os autos do processo {capa['numero']}" if capa["numero"] else f"o documento \"{r['titulo']}\""
    f = [("O arquivo anexo contém " if n == 1 else f"Os {n} arquivos anexos contêm ") + conteudo
         + (f" ({capa['classe']})" if capa["classe"] else "") + "."]
    if capa["partes"]:
        f.append(f"Partes: {'; '.join(capa['partes'][:8])}.")
    if r["docs"]:
        f.append("Comece pelo índice de documentos" + (", no início da parte 01." if n > 1 else ", no início do arquivo."))
        f.append(f"Cite sempre o Id do documento e a página (marcador \"## [Pág. N/{r['total']}]\"). Exemplo: Id 123, pág. 45.")
    else:
        f.append(f"Cite sempre a página (marcador \"## [Pág. N/{r['total']}]\").")
    if r["baixa"]:
        fx = faixas(r["baixa"])
        f.append("Estas páginas são pouco legíveis, não trate o texto delas como certo: "
                 + (", ".join(fx) if len(fx) <= 40 else "as marcadas com \"Baixa legibilidade\"") + ".")
    if r["divergentes"]:
        f.append("Páginas com o aviso \"Conferir no PDF\" têm números em dúvida: não os dê como certos.")
    aus = [d for d in r["docs"] if d["ausente"]]
    if aus:
        lista = "; ".join(f"{d['nome']} (Id {d['id']})" for d in aus) if len(aus) <= 25 else \
            "os marcados como AUSENTE no índice"
        f.append(f"Estes documentos não vieram nos autos, não presuma o conteúdo deles: {lista}.")
    f.append("No fim da resposta, inclua a lista \"Confirmar no PDF\", com "
             + ("Id, página" if r["docs"] else "página") + " e o que confirmar em cada ponto duvidoso que você usou.")
    f.append("Se a informação não estiver nos arquivos, diga que não encontrou.")
    return "\n".join(f)


def carregar_prompts(classe=""):
    """[(título, texto, destaque)] de prompts/*.txt; os indicados para a classe do processo vêm primeiro."""
    saida = []
    for arq in sorted(PROMPTS.glob("*.txt")):
        cab, _, corpo = arq.read_text(encoding="utf-8-sig").partition("\n---\n")
        meta = dict(l.split(":", 1) for l in cab.splitlines() if ":" in l)
        termos = [x.strip().lower() for x in meta.get("Indicado para", "").split(",") if x.strip()]
        destaque = any(x in classe.lower() for x in termos)
        saida.append((meta.get("Título", arq.stem).strip(), corpo.strip(), destaque))
    return sorted(saida, key=lambda p: not p[2])


# ---------- conversão ----------

def analisar(pdf):
    import pymupdf

    pymupdf.TOOLS.mupdf_display_errors(False)
    doc = pymupdf.open(pdf)
    if doc.needs_pass:
        raise ValueError("O PDF tem senha. Salve uma cópia sem senha e tente de novo.")
    if not doc.page_count:
        raise ValueError("O PDF não tem páginas.")
    textos = [p.get_text() for p in doc]
    return ler_capa(textos), ler_documentos(textos), len(textos)


def indice_md(r):
    aus = sum(d["ausente"] for d in r["docs"])
    md = ["## Índice de documentos", ""]
    if aus:
        md += [f"**AUSENTE** = não veio no PDF baixado do PJe ({aus} documentos). "
               "Baixar em \"Detalhes do processo\", agrupador \"Documentos\".", ""]
    md += ["| # | Id | Data | Págs. | Parte | Documento | Situação |", "|---|---|---|---|---|---|---|"]
    for k, d in enumerate(r["docs"], 1):
        parte = next((f"{j:02d}" for j, (a, b) in enumerate(r["partes"], 1) if a <= d["ini"] <= b), "-")
        pags = "-" if not d["ini"] else str(d["ini"]) if d["ini"] == d["fim"] else f"{d['ini']} a {d['fim']}"
        md.append(f"| {k} | {d['id']} | {d['data']} | {pags} | {parte} | {d['nome']} | "
                  f"{'**AUSENTE**' if d['ausente'] else 'ok'} |")
    return "\n".join(md)


def origem(docs, n):
    """(Id, página dentro do documento, nome) da página n do PDF."""
    d = next((d for d in docs if d["ini"] and d["ini"] <= n <= d["fim"]), None)
    return (d["id"], n - d["ini"] + d["pag_ini"], d["nome"]) if d else ("", "", "")


def com_origem(md, docs, n):
    """Põe o Id e a página do documento logo abaixo do marcador da página, pronto para citar."""
    id_, pag, nome = origem(docs, n)
    if not id_:
        return md
    cab, fim, corpo = md.partition("]")
    resto, _, corpo = corpo.partition("\n")
    return f"{cab}{fim}{resto}\n\n**Citar: Id {id_}, pág. {n} do PDF** (pág. {pag} do documento: {nome})\n{corpo}"


def lista_conferencia(r, pags):
    """Página HTML com o que conferir; cada linha abre o PDF na página certa."""
    url = Path(r["pdf"]).resolve().as_uri()
    e = html.escape
    linhas = []
    for p in pags:
        motivos = []
        if p["erro"]:
            motivos.append("O OCR falhou: ler no PDF")
        if p["baixa"]:
            motivos.append("Baixa legibilidade: o texto pode estar incompleto")
        if p["divergentes"]:
            motivos.append("Confirmar os números: " + "; ".join(p["divergentes"]))
        if motivos:
            n = p["pagina"]
            id_, pag, nome = origem(r["docs"], n)
            linhas.append(f'<tr><td><a href="{url}#page={n}" target="pdf">Abrir pág. {n}</a></td><td>{id_}</td>'
                          f"<td>{pag}</td><td>{e(nome)}</td><td>{e('. '.join(motivos))}</td></tr>")
    aus = "".join(f"<li>Id {d['id']}: {e(d['nome'])}</li>" for d in r["docs"] if d["ausente"])
    return f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Conferência {e(r['titulo'])}</title>
<style>body{{font:15px "Segoe UI",sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #ccc;padding:6px 8px;text-align:left;vertical-align:top}}th{{background:#eee;position:sticky;top:0}}
td:first-child{{white-space:nowrap}}</style>
<h1>Lista de conferência: {e(r['titulo'])}</h1>
<p>Clique na página para abrir o PDF original no ponto certo. Se o PDF mudar de pasta, os links deixam de funcionar.</p>
{f'<h2>Documentos que não vieram no PDF: baixar no PJe</h2><ul>{aus}</ul>' if aus else ''}
<h2>Páginas a conferir ({len(linhas)})</h2>
<table><tr><th>PDF</th><th>Id</th><th>Pág. do documento</th><th>Documento</th><th>O que conferir</th></tr>
{''.join(linhas)}</table></html>"""


def _ler_andamento(arq, marca):
    """Páginas já convertidas de uma execução interrompida do mesmo PDF."""
    feitas = {}
    if arq.exists():
        linhas = arq.read_text(encoding="utf-8").split("\n")
        if linhas[0] == marca:
            for l in linhas[1:]:
                try:
                    p = json.loads(l)
                    feitas[p["pagina"]] = p
                except ValueError:  # última linha cortada pela interrupção
                    pass
    return feitas


def processos_possiveis():
    """Quantos processos cabem no processador e na memória livre."""

    class Memoria(ctypes.Structure):
        _fields_ = [("tamanho", ctypes.c_ulong), ("uso", ctypes.c_ulong)] + [
            (c, ctypes.c_ulonglong) for c in ("ram", "ram_livre", "total", "livre", "virt", "virt_livre", "ext")]

    m = Memoria(tamanho=ctypes.sizeof(Memoria))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    cabem = int(min(m.ram_livre, m.livre) / 2**30 / GB_POR_PROCESSO)
    return max(1, min((os.cpu_count() or 2) - 2, cabem))


def _rodar(ex, pdf, total, feitas, f, progresso, cancelar):
    pend = {ex.submit(leitor.converter_pagina, (str(pdf), i, total)) for i in range(total) if i + 1 not in feitas}
    inicio = len(feitas)
    while pend:
        prontas, pend = wait(pend, timeout=0.5, return_when=FIRST_COMPLETED)
        for fut in prontas:
            p = fut.result()
            feitas[p["pagina"]] = p
            f.write(json.dumps(p) + "\n")
        f.flush()
        progresso(len(feitas), total, inicio)
        if cancelar():
            raise Cancelado


def converter(pdf, maximo=10, destino=None, progresso=lambda feitas, total, inicio: None, cancelar=lambda: False):
    """Converte e devolve o resumo (também gravado em resultado.json)."""
    pdf = Path(pdf)
    if not Path(leitor.TESSERACT).exists():
        raise FileNotFoundError(f"Tesseract não encontrado em {leitor.TESSERACT}")
    capa, docs, total = analisar(pdf)
    titulo = capa["numero"] or pdf.stem
    raiz = Path(destino or pdf.parent) / f"{titulo} - convertido"
    raiz.mkdir(parents=True, exist_ok=True)
    andamento = raiz / "andamento.jsonl"
    marca = json.dumps([pdf.name, pdf.stat().st_size, total])
    feitas = _ler_andamento(andamento, marca)
    progresso(len(feitas), total, len(feitas))
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # o PC não dorme durante a conversão
    n = processos_possiveis()
    try:
        with andamento.open("w", encoding="utf-8") as f:
            f.write("\n".join([marca] + [json.dumps(p) for p in feitas.values()]) + "\n")
            while len(feitas) < total:
                ex = ProcessPoolExecutor(n)
                try:
                    _rodar(ex, pdf, total, feitas, f, progresso, cancelar)
                except BrokenProcessPool:  # o Windows derrubou um processo, quase sempre por falta de memória
                    if n == 1:
                        raise RuntimeError("Faltou memória no computador. Feche outros programas e clique em Converter: "
                                           "a conversão continua de onde parou.") from None
                    n = max(1, n // 2)
                finally:
                    ex.shutdown(wait=True, cancel_futures=True)
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
    pags = [feitas[i] for i in range(1, total + 1)]  # KeyError aqui = página perdida: melhor falhar

    partes = dividir(total, docs, maximo)
    nome = re.sub(r'[<>:"/\\|?*]', "_", titulo)
    r = {
        "titulo": titulo, "pdf": str(pdf), "total": total, "capa": capa, "docs": docs, "partes": partes,
        "arquivos": [f"{nome}_parte{k:02d}_p{a:04d}-{b:04d}.md" for k, (a, b) in enumerate(partes, 1)],
        "ocr": sum("OCR" in p["metodo"] for p in pags), "baixa": [p["pagina"] for p in pags if p["baixa"]],
        "divergentes": [p["pagina"] for p in pags if p["divergentes"]],
        "erros": [p["pagina"] for p in pags if p["erro"]],
    }
    envio = raiz / PASTA_ENVIO
    envio.mkdir(exist_ok=True)
    for velho in envio.glob("*_parte??_p*.md"):  # de uma conversão anterior com outra divisão
        velho.unlink()
    for k, (a, b) in enumerate(partes):
        cab = f"# Autos {titulo}: parte {k + 1:02d} de {len(partes):02d}\n\nPáginas {a} a {b} de {total}\n"
        if k == 0 and docs:
            cab += "\n" + indice_md(r) + "\n"
        (envio / r["arquivos"][k]).write_text(cab + "".join(com_origem(p["md"], docs, p["pagina"]) for p in pags[a - 1: b]), encoding="utf-8")
    (raiz / "conferencia.html").write_text(lista_conferencia(r, pags), encoding="utf-8")
    for p in pags:
        p["id"], p["pagina_no_documento"], p["documento"] = origem(docs, p["pagina"])
    cols = ("pagina", "id", "pagina_no_documento", "documento", "metodo", "confianca", "cobertura", "divergentes")
    (raiz / "conferencia.csv").write_text(
        ";".join(cols) + "\n" + "".join(
            ";".join(", ".join(p[c]) if c == "divergentes" else str(p[c]).replace(";", ",") for c in cols) + "\n"
            for p in pags), encoding="utf-8-sig")
    (raiz / "resultado.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    andamento.unlink()
    r["raiz"] = str(raiz)
    return r


def abrir_resultado(pasta):
    r = json.loads((Path(pasta) / "resultado.json").read_text(encoding="utf-8"))
    r["raiz"] = str(pasta)
    return r


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    t0 = time.time()
    res = converter(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 10,
                    destino=sys.argv[3] if len(sys.argv) > 3 else None,
                    progresso=lambda f, t, i: print(f"\r{f}/{t}", end="", flush=True))
    print(f"\n{time.time() - t0:.0f}s\n{res['raiz']}\n\n{prompt_base(res)}")
