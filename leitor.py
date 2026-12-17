"""Leitura de uma página de PDF: texto nativo e OCR Tesseract em português. Nada sai do computador."""
import os
import re
import subprocess
import unicodedata
from pathlib import Path

# 1 thread por biblioteca: o paralelismo vem dos processos. Sem isto, cada processo reserva 1,3 GB em vez de 0,35 GB.
os.environ["OMP_THREAD_LIMIT"] = os.environ["OPENBLAS_NUM_THREADS"] = "1"
TESSDATA = str(Path(__file__).with_name("tessdata"))
EMBUTIDO = Path(__file__).with_name("tesseract") / "tesseract.exe"  # só existe no executável
TESSERACT = str(EMBUTIDO) if EMBUTIDO.exists() else r"C:\Program Files\Tesseract-OCR\tesseract.exe"
SEM_JANELA = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # senão cada OCR pisca um terminal na tela
MIN_CHARS = 100  # abaixo disso (sem o rodapé do PJe), a página é tratada como imagem
CONF_REFORCO = 80  # abaixo disso, a página escaneada ganha duas leituras com os traços reforçados
CONF_GIRO = 50  # abaixo disso, testa se a página foi digitalizada de lado ou de cabeça para baixo
CONF_AVISO = 65  # abaixo disso, mesmo na melhor leitura, a página recebe aviso de baixa legibilidade
MIN_NOVAS = 6  # palavras que só o OCR viu para anexá-lo a uma página com texto nativo
RODAPE_PJE = re.compile(
    r"^\s*(Assinado eletronicamente por|https?://pje|N.mero do documento|Este documento foi gerado|Num\. \d+ - P.g)",
    re.I,
)
NUMERO = re.compile(
    r"\d{1,3}(?:\.\d{3})*,\d{2}(?!\d)|\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{2}/\d{2}/\d{4}"
)


def precisa_ocr(texto):
    corpo = "".join(l for l in texto.splitlines() if not RODAPE_PJE.match(l))
    return len(re.sub(r"\s", "", corpo)) < MIN_CHARS


def palavras(texto, minimo=1):
    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not unicodedata.combining(c))
    return [p for p in re.findall(r"[a-z0-9]+", t) if len(p) >= minimo]


def area_sem_rodape(page):
    """Recorte acima do rodapé do PJe (que é texto nativo) e dos QR codes ao lado dele."""
    r = page.rect
    ys = [l["bbox"][1] for b in page.get_text("dict")["blocks"] for l in b.get("lines", [])
          if l["bbox"][1] > r.height * 0.75 and RODAPE_PJE.match("".join(s["text"] for s in l["spans"]))]
    if not ys:
        return r
    imagens = [i["bbox"] for i in page.get_image_info()]
    qrs = [b for b in imagens if b[2] - b[0] < 70 and b[3] - b[1] < 70 and b[1] > r.height * 0.75]
    corpo = [b[3] for b in imagens if b not in qrs and b[1] < min(ys)]
    fim = max([min(ys + [b[1] for b in qrs])] + [y for y in corpo if y < r.height * 0.97])
    return type(r)(0, 0, r.width, fim - 0.5)


def ocr(page, dpi, clip, reforco=False, giro=0):
    """Devolve (texto, palavras[(x, y, w, h, conf, txt)], pixmap). `reforco` engrossa traços falhados; `giro` = quartos de volta."""
    import pymupdf

    pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csGRAY)
    if reforco or giro:
        import numpy as np
        from scipy.ndimage import gaussian_filter, minimum_filter

        a = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.stride)[:, : pix.w]
        if reforco:
            a = gaussian_filter(minimum_filter(a, 3).astype(float), dpi / 200).astype(np.uint8)
        a = np.rot90(a, giro)
        pix = pymupdf.Pixmap(pymupdf.csGRAY, a.shape[1], a.shape[0], a.tobytes(), 0)
        pix.set_dpi(dpi, dpi)
    r = subprocess.run(
        [TESSERACT, "stdin", "stdout", "--tessdata-dir", TESSDATA, "-l", "por", "--dpi", str(dpi),
         "--psm", "4", "-c", "tessedit_create_tsv=1"],
        input=pix.tobytes("png"), capture_output=True, timeout=300, creationflags=SEM_JANELA,
    )
    if r.returncode:
        raise RuntimeError(r.stderr.decode("utf-8", "replace")[-200:])
    ws, linhas, chave, par = [], [], None, None
    for l in r.stdout.decode("utf-8").splitlines()[1:]:
        c = l.split("\t")
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        ws.append((*map(int, c[6:10]), float(c[10]), c[11]))
        if c[2:4] != par and linhas:
            linhas.append([])
        if c[2:5] != chave:
            linhas.append([])
        chave, par = c[2:5], c[2:4]
        linhas[-1].append(c[11])
    return "\n".join(" ".join(l) for l in linhas), ws, pix


def cobertura(pix, ws):
    """Fração dos traços com tamanho de letra que ficou dentro de alguma palavra lida."""
    import numpy as np
    from scipy.ndimage import find_objects, label

    a = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.stride)[:, : pix.w] < 140
    lido = np.zeros_like(a)
    for x, y, w, h, *_ in ws:
        lido[max(0, y - 4): y + h + 4, max(0, x - 4): x + w + 4] = True
    dentro = total = 0
    f = pix.xres / 200
    for s in find_objects(label(a)[0]):
        h, w = s[0].stop - s[0].start, s[1].stop - s[1].start
        if 11 * f <= h <= 45 * f and 4 * f <= w <= 60 * f:  # tamanho de letra
            total += 1
            dentro += bool(lido[(s[0].start + s[0].stop) // 2, (s[1].start + s[1].stop) // 2])
    return dentro / total if total else 1.0


def confianca(leitura):
    ws = leitura[1]
    return sum(w[4] * len(w[5]) for w in ws) / max(1, sum(len(w[5]) for w in ws))


def acertos(leitura):
    """Caracteres lidos com confiança razoável."""
    return sum(len(w[5]) for w in leitura[1] if w[4] > 60)


def em_branco(leitura):
    """Nada lido e quase nenhuma tinta na página."""
    import numpy as np

    _, ws, pix = leitura
    return bool(pix) and not ws and (np.frombuffer(pix.samples, np.uint8) < 140).mean() < 0.002


def tem_imagem(page):
    """Há imagem que possa conter texto? Ignora os QR codes do PJe e logotipos pequenos."""
    area = abs(page.rect)
    return any(abs(page.rect & i["bbox"]) > 0.02 * area for i in page.get_image_info())


def converter_pagina(tarefa):
    """(pdf, índice, total) -> dict com o Markdown da página e os dados de validação."""
    import pymupdf
    import pymupdf4llm

    pdf, i, total = tarefa
    doc = pymupdf.open(pdf)
    page = doc[i]
    bruto = page.get_text()
    escaneada = precisa_ocr(bruto)
    erro = ""
    vazia = [("", [], None)] * 2
    corpo_nativo = sum(len(l) for l in bruto.splitlines() if not RODAPE_PJE.match(l))
    try:
        clip = area_sem_rodape(page)
        # página com bastante texto nativo e sem imagem relevante dispensa o OCR
        pular = not escaneada and corpo_nativo > 400 and not tem_imagem(page)
        leituras = vazia if pular else [ocr(page, dpi, clip) for dpi in (200, 300)]
    except Exception as e:
        erro, leituras = f"OCR falhou: {e!r}", vazia
    outra = ""
    branca = escaneada and not erro and all(map(em_branco, leituras))
    if escaneada and not erro and not branca and max(map(confianca, leituras)) < CONF_REFORCO:
        leituras += [ocr(page, 400, clip)]  # letra miúda, como em prints de tela
        leituras += [ocr(page, dpi, clip, reforco=True) for dpi in (200, 300)]
        if max(map(confianca, leituras)) < CONF_GIRO:
            giradas = [ocr(page, 200, clip, giro=g) for g in (1, 2, 3)]
            melhor = max(giradas, key=confianca)
            if confianca(melhor) > max(map(confianca, leituras)) + 20:
                g = giradas.index(melhor) + 1
                em_pe = max(leituras, key=acertos)
                if acertos(em_pe) >= 20:  # frente de pé e verso girado na mesma folha, como em RG: guarda os dois
                    outra = f"\n\n### Leitura da mesma página na orientação original\n\n{em_pe[0]}"
                leituras = [melhor, ocr(page, 300, clip, giro=g)]
    pontos = [acertos(l) for l in leituras]
    ordem = sorted(range(len(leituras)), key=lambda k: -pontos[k])
    if pontos[0] * 1.02 >= pontos[ordem[0]]:  # empate técnico: fica a leitura a 200 dpi
        ordem.remove(0)
        ordem.insert(0, 0)
    txt, ws, pix = leituras[ordem[0]]
    conf = confianca(leituras[ordem[0]])
    cob = cobertura(pix, ws) if pix else 0
    div = sorted(set(NUMERO.findall(txt)) ^ set(NUMERO.findall(leituras[ordem[1]][0])))
    aviso = f"\n\n> Conferir no PDF, números que divergem entre as duas leituras do OCR: {'; '.join(div)}" if div else ""

    baixa = escaneada and not branca and (conf < CONF_AVISO or bool(outra))
    if escaneada:
        if branca:
            txt = "(página em branco)"
        elif baixa:
            aviso = "\n\n> Baixa legibilidade na digitalização de origem: texto incompleto, conferir no PDF." + aviso
        metodo = "OCR"
        corpo = f"{txt}{outra}{aviso}\n\n{bruto.strip()}"
    else:
        metodo = "texto"
        try:
            corpo = pymupdf4llm.to_markdown(doc, pages=[i], use_ocr=False, show_progress=False).strip()
        except Exception:
            corpo = ""
        junto = "".join(palavras(corpo))  # sem espaços nem hífens, para tolerar a junção de palavras partidas
        if any(p not in junto for p in palavras(bruto)):  # o conversor omitiu algo: entra o texto bruto completo
            metodo = "texto simples"
            corpo = bruto.strip()
        nativas = "".join(palavras(bruto))
        novas = {p for w in ws if w[4] > 70 for p in palavras(w[5], 4) if p not in nativas}
        if len(novas) >= MIN_NOVAS:
            metodo = "texto + OCR"
            corpo += f"\n\n### Leitura por OCR da página inteira (inclui o texto das imagens)\n\n{txt}{aviso}"
        else:
            div = []
    if erro:
        metodo += f"; {erro}"
    pymupdf.TOOLS.store_shrink(100)  # solta as imagens em cache
    tag = "" if metodo == "texto" else f" ({metodo})"
    md = f"\n\n---\n\n## [Pág. {i + 1}/{total}]{tag}\n\n{corpo}\n"
    return {
        "pagina": i + 1, "md": md, "metodo": metodo, "confianca": round(conf), "cobertura": round(cob, 2),
        "divergentes": div, "baixa": baixa, "erro": erro,
    }
