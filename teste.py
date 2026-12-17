"""Teste rápido: python teste.py. Gera um PDF do tipo PJe, converte, interrompe, retoma e confere."""
import shutil
import tempfile
from pathlib import Path

import pymupdf

import motor

TEXTO = "CONTRATO DE LOCAÇÃO\nO valor do aluguel é de R$ 1.234,56 por mês.\nPrazo de doze meses a partir de 01/02/2025.\n" * 5


def criar(arq):
    d = pymupdf.open()
    d.new_page().insert_text((50, 50), "PJe - Processo Judicial Eletrônico\nNúmero: 0000001-11.2026.8.14.0301\n"
                             "Classe: AGRAVO DE INSTRUMENTO\nPartes\nAdvogados\n"
                             "FULANO LTDA (AGRAVANTE) BELTRANO (ADVOGADO)\nSICRANO (AGRAVADO)\nDocumentos\nId.\nData\n"
                             "11111111\n01/01/2026\n10:00\nPetição Inicial\nPetição Inicial\n"
                             "22222222\n01/01/2026\n10:00\nContrato escaneado\n"
                             "33333333\n01/01/2026\n10:00\nLaudo\n")

    def pagina(id_, n, texto="", giro=None):
        p = d.new_page()
        if giro is None:
            p.insert_text((50, 60), texto, fontsize=12)
        else:  # simula escaneado: só imagem
            f = pymupdf.open()
            f.new_page().insert_text((50, 60), texto, fontsize=12)
            pix = f[0].get_pixmap(dpi=200, clip=(0, 0, 595, 595))
            p.insert_image((0, 60, 595, 655), stream=pix.tobytes("png"), rotate=giro)
        p.insert_text((50, 815), f"Num. {id_} - Pág. {n}", fontsize=8)

    pagina("11111111", 1, TEXTO * 2)
    pagina("22222222", 1, TEXTO, giro=0)
    pagina("22222222", 2, TEXTO, giro=90)
    pagina("33333333", 1, "Por motivo técnico, este documento não pode ser adicionado à compilação")
    d.save(arq)


if __name__ == "__main__":
    assert motor.faixas([3, 1, 2, 9]) == ["1 a 3", "9"]
    docs = [{"ini": i} for i in (1, 280, 775, 1003)]
    for maximo in (1, 2, 3, 10):
        p = motor.dividir(1253, docs, maximo)
        assert len(p) <= maximo and p[0][0] == 1 and p[-1][1] == 1253
        assert all(a[1] + 1 == b[0] and b[0] in (280, 775, 1003) for a, b in zip(p, p[1:]))
    assert [b - a + 1 for a, b in motor.dividir(900, [], 10)] == [300, 300, 300]  # sem índice: corta por tamanho
    assert len(motor.dividir(3000, [{"ini": 1}], 4)) <= 4  # documento gigante

    tmp = Path(tempfile.mkdtemp())
    try:
        criar(tmp / "autos.pdf")
        feitas = []
        try:  # interrompe logo no começo e depois retoma
            motor.converter(tmp / "autos.pdf", 3, progresso=lambda f, t, i: feitas.append(f), cancelar=lambda: feitas[-1] >= 1)
        except motor.Cancelado:
            pass
        inicio, n_proc = [], []
        original = motor.ProcessPoolExecutor

        class Pool(original):  # derruba um processo na primeira tentativa, como faz a falta de memória
            def __init__(self, n):
                super().__init__(n)
                n_proc.append(n)

            def submit(self, *a):
                fut = super().submit(*a)
                if len(n_proc) == 1:
                    next(iter(self._processes.values())).kill()
                return fut

        motor.ProcessPoolExecutor, motor.processos_possiveis = Pool, lambda: 4
        r = motor.converter(tmp / "autos.pdf", 3, progresso=lambda f, t, i: inicio.append(i))
        assert n_proc == [4, 2], f"não se recuperou da queda: {n_proc}"
        assert inicio[0] >= 1, "não retomou"
        assert r["capa"]["partes"] == ["FULANO LTDA (agravante)", "SICRANO (agravado)"], r["capa"]
        assert [(d["id"], d["ini"], d["fim"], d["ausente"]) for d in r["docs"]] == [
            ("11111111", 2, 2, False), ("22222222", 3, 4, False), ("33333333", 5, 5, True)], r["docs"]
        md = "".join((Path(r["raiz"]) / motor.PASTA_ENVIO / a).read_text(encoding="utf-8") for a in r["arquivos"])
        assert md.count("## [Pág. ") == 5
        assert md.count("1.234,56") >= 20, "valor não lido na página escaneada ou girada"
        assert "22222222 - Pág. 2" in md
        assert "## [Pág. 4/5] (OCR)\n\n**Citar: Id 22222222, pág. 4 do PDF** (pág. 2 do documento: Contrato escaneado)" in md
        conf = motor.lista_conferencia(r, [{"pagina": 4, "erro": "", "baixa": False, "divergentes": ["1.234,56"]}])
        assert "autos.pdf#page=4" in conf and "22222222" in conf and "1.234,56" in conf and "Laudo" in conf
        assert (Path(r["raiz"]) / "conferencia.html").exists()
        p = motor.prompt_base(r)
        assert "Laudo (Id 33333333)" in p and "0000001-11.2026.8.14.0301" in p
        assert motor.carregar_prompts("AGRAVO DE INSTRUMENTO")[0][2]
    finally:
        shutil.rmtree(tmp)
    print("ok")
