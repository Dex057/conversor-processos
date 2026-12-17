<div align="center">

# ⚖️ Conversor de Processos

**Transforma os autos do PJe em Markdown pronto para IA, com OCR, sem tirar nada do seu computador.**

![Windows](https://img.shields.io/badge/Windows-64%20bits-0078D6)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![OCR](https://img.shields.io/badge/OCR-Tesseract%205-5C3EE8)
![Offline](https://img.shields.io/badge/100%25-offline-2E7D32)
![Licença](https://img.shields.io/badge/licen%C3%A7a-AGPL--3.0-blue)

<a href="https://github.com/Dex057/conversor-processos/releases/latest/download/Instalar-Conversor-de-Processos.exe"><img src="https://img.shields.io/badge/%E2%AC%87%20Baixar%20para%20Windows-148%20MB-2E7D32?style=for-the-badge" alt="Baixar para Windows" height="44"></a>

<img src="imagens/janela.png" alt="Janela do programa com um processo fictício convertido e o prompt sugerido" width="820">

</div>

## O problema

Você baixa os autos completos do PJe e recebe um PDF com milhares de páginas, boa parte escaneada. A IA não aceita o arquivo, ou aceita e ignora o que é imagem. E, quando responde, ninguém sabe de que página saiu a informação.

## O que ele faz

- 📚 **Divide sem picotar.** Gera até o número de arquivos que você escolher e corta entre um documento e outro. Só divide um documento ao meio se ele for gigante.
- 🔍 **Lê página escaneada.** Faz OCR em português, com pelo menos duas leituras de cada página. Se a qualidade for ruim, reforça os traços, aumenta a resolução e testa se a folha está de lado.
- 📌 **Deixa a citação pronta.** Cada página sai com o Id do documento, a página do PDF e a página dentro do documento.
- 🚨 **Avisa quando não tem certeza.** Se as leituras divergem em um valor, data, CPF ou CNPJ, o número vai para a lista de conferência.
- 🕳️ **Acha documento que não veio.** Identifica o que o PJe deixou de fora da compilação e diz o Id para você baixar.
- 💬 **Sugere o prompt.** Monta o contexto do processo e destaca os prompts que combinam com a classe (agravo, mandado de segurança, execução e outras).
- ⏯️ **Continua de onde parou.** Faltou luz ou você clicou em Parar? As páginas prontas ficam guardadas.

## Como funciona

```mermaid
flowchart LR
    A[PDF dos autos] --> B[Lê a capa e o índice do PJe]
    B --> C{A página tem texto?}
    C -->|Sim| D[Extrai o texto]
    C -->|Não| E[OCR em duas leituras]
    D --> F[Marca Id e página]
    E --> F
    F --> G[Arquivos .md]
    F --> H[Lista de conferência]
    F --> I[Prompt sugerido]
```

## Como fica

Cada página do Markdown sai assim:

```markdown
## [Pág. 10/10] (OCR)

**Citar: Id 10000005, pág. 10 do PDF** (pág. 2 do documento: Recibos (digitalizados))

Multa de R$ 246,91 e caução de R$ 3 703,68 ...

> Conferir no PDF, números que divergem entre as duas leituras do OCR: 702,68; 703,65; 703,68
```

E a lista de conferência traz links que abrem o PDF na página certa:

<img src="imagens/conferencia.png" alt="Lista de conferência com links para as páginas do PDF" width="820">

<sub>O processo das imagens é fictício.</sub>

## Instalar

1. [Baixe o instalador](https://github.com/Dex057/conversor-processos/releases/latest/download/Instalar-Conversor-de-Processos.exe) e abra.
2. Se aparecer "O Windows protegeu o computador", clique em **Mais informações › Executar assim mesmo**. O aviso aparece porque o instalador não tem assinatura digital paga.
3. Avance até o fim e use o atalho **Conversor de Processos**.

Vem com tudo embutido: não precisa de Python, de Tesseract nem de senha de administrador. Ocupa cerca de 500 MB e, depois de instalado, funciona sem internet.

## Como usar

1. Escolha o PDF e o máximo de arquivos.
2. Clique em **Converter**.
3. Envie para a IA tudo o que estiver em `arquivos_para_enviar` e cole o **prompt sugerido**.
4. Confira na **Lista de conferência** o que for usar na peça.

O resultado fica em uma pasta ao lado do PDF:

```
<número do processo> - convertido/
├── arquivos_para_enviar/   os .md, com o índice no começo da parte 01
├── conferencia.html        o que conferir, com link para a página
├── conferencia.csv         método, confiança e dúvidas de cada página
└── resultado.json          usado por "Abrir conversão anterior"
```

Funciona também com PDF que não é do PJe. Nesse caso, a citação sai só pela página, sem o Id.

## Rodar pelo código

Precisa de Windows, Python 3.12 e [Tesseract 5](https://github.com/UB-Mannheim/tesseract/wiki) instalado em `C:\Program Files\Tesseract-OCR`. O modelo de português já vem no repositório.

```powershell
git clone https://github.com/Dex057/conversor-processos.git
cd conversor-processos
pip install -r requirements.txt
python app.pyw
```

Sem janela: `python motor.py "C:\caminho\autos.pdf" 10`

Teste: `python teste.py`

## Gerar o instalador

```powershell
python -m venv _build/venv
_build/venv/Scripts/pip install -r requirements.txt pyinstaller
# instale o Inno Setup 6 em _build/inno
_build/venv/Scripts/python gerar_exe.py
```

Sai em `dist/Instalar Conversor de Processos.exe`.

## Criar seus prompts

Cada arquivo de `prompts/` é um prompt. Copie um deles e mude o texto:

```
Título: Nome que aparece na lista
Indicado para: agravo, apelação
---
Texto do prompt.
```

Se "Indicado para" combinar com a classe do processo, o prompt ganha ★ e sobe na lista. No programa instalado, a pasta é `%APPDATA%\Conversor de Processos\prompts` e não é apagada ao atualizar ou desinstalar.

## Por dentro

| Arquivo | Papel |
|---|---|
| `leitor.py` | Lê uma página: texto nativo, OCR, giro, reforço e comparação das leituras |
| `motor.py` | Lê a capa, divide, distribui as páginas entre processos, retoma e monta a saída |
| `app.pyw` | Janela em tkinter |
| `gerar_exe.py`, `instalador.iss` | Geram o instalador |
| `teste.py` | Cria um PDF, converte, interrompe, derruba um processo, retoma e confere |

O número de processos em paralelo é calculado pela memória livre. Se o Windows derrubar um deles, a conversão continua com a metade.

## Limites

- **OCR erra.** Um valor pode sair errado sem aviso, se as leituras errarem igual. Confira no PDF todo número que for para uma peça.
- **Letra de mão, carimbo e foto ruim** continuam difíceis de ler.
- **Sigilo:** a conversão é toda local, mas enviar os arquivos para uma IA é decisão sua. Veja antes se o processo corre em segredo de justiça e quais são as regras do serviço.

## Licença

[AGPL-3.0](LICENSE), a mesma do [PyMuPDF](https://github.com/pymupdf/PyMuPDF), que faz a leitura dos PDFs. O OCR é do [Tesseract](https://github.com/tesseract-ocr/tesseract), e o modelo `tessdata/por.traineddata` também vem do projeto Tesseract (Apache 2.0).
