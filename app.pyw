"""Janela do Conversor de Processos."""
import os
import queue
import sys
import threading
import time
import tkinter as tk
from multiprocessing import freeze_support
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import motor


class App(tk.Tk):
    def __init__(self, pdf=""):
        super().__init__()
        self.title("Conversor de Processos")
        self.geometry("980x700")
        self.minsize(820, 600)
        self.fila, self.thread, self.parar, self.resultado = queue.Queue(), None, threading.Event(), None
        self.pdf, self.maximo = tk.StringVar(value=pdf), tk.IntVar(value=10)
        self.status = tk.StringVar(value="Escolha o PDF do processo.")
        self.protocol("WM_DELETE_WINDOW", self.fechar)

        topo = ttk.Frame(self, padding=12)
        topo.pack(fill="x")
        topo.columnconfigure(1, weight=1)
        ttk.Label(topo, text="PDF do processo").grid(row=0, column=0, sticky="w")
        ttk.Entry(topo, textvariable=self.pdf).grid(row=0, column=1, sticky="ew", padx=8)
        self.b_pdf = ttk.Button(topo, text="Escolher...", command=self.escolher)
        self.b_pdf.grid(row=0, column=2)
        linha = ttk.Frame(topo)
        linha.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        ttk.Label(linha, text="Máximo de arquivos").pack(side="left")
        ttk.Spinbox(linha, from_=1, to=50, width=5, textvariable=self.maximo).pack(side="left", padx=8)
        self.b_ir = ttk.Button(linha, text="Converter", command=self.converter)
        self.b_ir.pack(side="left", padx=4)
        self.b_parar = ttk.Button(linha, text="Parar", command=self.parar.set, state="disabled")
        self.b_parar.pack(side="left", padx=4)
        self.b_abrir = ttk.Button(linha, text="Abrir conversão anterior...", command=self.abrir_anterior)
        self.b_abrir.pack(side="right")
        self.barra = ttk.Progressbar(topo)
        self.barra.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(12, 4))
        ttk.Label(topo, textvariable=self.status).grid(row=3, column=0, columnspan=3, sticky="w")

        self.resumo = tk.Text(self, height=9, wrap="word", relief="flat", padx=12, pady=8, state="disabled",
                              font=("Segoe UI", 10), background=self.cget("background"))
        self.resumo.pack(fill="x")

        pe = ttk.Frame(self, padding=(12, 0, 12, 12))
        pe.pack(side="bottom", fill="x")  # antes do meio: senão a caixa de texto empurra os botões para fora

        meio = ttk.LabelFrame(self, text="Prompt sugerido (pode editar antes de copiar)", padding=8)
        meio.pack(fill="both", expand=True, padx=12, pady=(4, 8))
        self.lista = tk.Listbox(meio, width=40, exportselection=False, font=("Segoe UI", 10), activestyle="none")
        self.lista.pack(side="left", fill="y")
        self.lista.bind("<<ListboxSelect>>", lambda e: self.mostrar_prompt())
        self.texto = tk.Text(meio, wrap="word", font=("Segoe UI", 10), padx=8, pady=6, undo=True)
        rol = ttk.Scrollbar(meio, command=self.texto.yview)
        self.texto.configure(yscrollcommand=rol.set)
        rol.pack(side="right", fill="y")
        self.texto.pack(side="left", fill="both", expand=True, padx=(8, 0))

        self.b_copiar = ttk.Button(pe, text="Copiar prompt", command=self.copiar, state="disabled")
        self.b_copiar.pack(side="left")
        self.b_pasta = ttk.Button(pe, text="Abrir pasta dos arquivos", command=self.abrir_pasta, state="disabled")
        self.b_pasta.pack(side="left", padx=8)
        self.b_conf = ttk.Button(pe, text="Lista de conferência", command=self.abrir_conferencia, state="disabled")
        self.b_conf.pack(side="left")
        ttk.Button(pe, text="Editar biblioteca de prompts", command=lambda: os.startfile(motor.PROMPTS)).pack(side="right")

    def escolher(self):
        f = filedialog.askopenfilename(title="PDF do processo", filetypes=[("PDF", "*.pdf")])
        if f:
            self.pdf.set(f)

    def converter(self):
        pdf = Path(self.pdf.get().strip().strip('"'))
        try:
            maximo = self.maximo.get()
        except tk.TclError:
            maximo = 0
        if pdf.suffix.lower() != ".pdf" or not pdf.is_file():
            return messagebox.showwarning("Conversor", "Escolha um arquivo PDF que exista.")
        if maximo < 1:
            return messagebox.showwarning("Conversor", "O máximo de arquivos deve ser 1 ou mais.")
        self.parar.clear()
        self.ocupado(True)
        self.status.set("Lendo a capa e o índice do processo...")
        self.t0 = time.time()

        def rodar():
            try:
                r = motor.converter(pdf, maximo, progresso=lambda *a: self.fila.put(("andou", a)),
                                    cancelar=self.parar.is_set)
                self.fila.put(("fim", r))
            except motor.Cancelado:
                self.fila.put(("parou", None))
            except Exception as e:
                self.fila.put(("erro", e))

        self.thread = threading.Thread(target=rodar, daemon=True)
        self.thread.start()
        self.after(200, self.ler_fila)

    def ler_fila(self):
        while not self.fila.empty():
            tipo, v = self.fila.get()
            if tipo == "andou":
                feitas, total, inicio = v
                self.barra.configure(maximum=total, value=feitas)
                txt = f"Página {feitas} de {total}"
                if feitas - inicio >= 20 and feitas < total:
                    seg = (time.time() - self.t0) / (feitas - inicio) * (total - feitas)
                    txt += f"  |  faltam cerca de {max(1, round(seg / 60))} min"
                self.status.set("Parando..." if self.parar.is_set() else txt)
                continue
            self.ocupado(False)
            if tipo == "fim":
                self.status.set(f"Pronto em {max(1, round((time.time() - self.t0) / 60))} min.")
                self.mostrar(v)
                self.bell()
            elif tipo == "parou":
                self.status.set("Parado. As páginas prontas foram guardadas: clique em Converter para continuar.")
            else:
                self.status.set("Não deu certo.")
                messagebox.showerror("Conversor", str(v))
            return
        self.after(200, self.ler_fila)

    def ocupado(self, sim):
        for b in (self.b_ir, self.b_pdf, self.b_abrir):
            b.configure(state="disabled" if sim else "normal")
        self.b_parar.configure(state="normal" if sim else "disabled")

    def abrir_anterior(self):
        p = filedialog.askdirectory(title="Pasta \"... - convertido\"")
        if p:
            try:
                self.mostrar(motor.abrir_resultado(p))
                self.status.set("Conversão anterior aberta.")
            except (OSError, ValueError):
                messagebox.showwarning("Conversor", "Essa pasta não tem uma conversão terminada.")

    def mostrar(self, r):
        self.resultado = r
        aus = [d for d in r["docs"] if d["ausente"]]
        l = [f"{r['titulo']}  |  {r['capa']['classe'] or 'PDF sem capa do PJe'}",
             f"{r['total']} páginas em {len(r['arquivos'])} arquivo(s), {len(r['docs'])} documentos, {r['ocr']} páginas lidas por OCR.",
             f"Arquivos em: {Path(r['raiz']) / motor.PASTA_ENVIO}"]
        if r["baixa"]:
            l.append(f"Pouco legíveis ({len(r['baixa'])}): págs. " + ", ".join(motor.faixas(r["baixa"])))
        if r["divergentes"]:
            l.append(f"Números a conferir em {len(r['divergentes'])} páginas (clique em Lista de conferência).")
        if r["erros"]:
            l.append("ERRO de OCR, ver no PDF: págs. " + ", ".join(motor.faixas(r["erros"])))
        if aus:
            l.append(f"ATENÇÃO: {len(aus)} documento(s) não vieram no PDF, baixe no PJe: "
                     + "; ".join(f"{d['nome'].replace(' Documento de Comprovação', '')} (Id {d['id']})" for d in aus))
        self.resumo.configure(state="normal")
        self.resumo.delete("1.0", "end")
        self.resumo.insert("1.0", "\n".join(l))
        self.resumo.configure(state="disabled")
        self.base = motor.prompt_base(r)
        self.prompts = [("Só o contexto do processo", "", False)] + motor.carregar_prompts(r["capa"]["classe"])
        self.lista.delete(0, "end")
        for titulo, _, destaque in self.prompts:
            self.lista.insert("end", ("★ " if destaque else "    ") + titulo)
        self.lista.selection_set(0)
        self.mostrar_prompt()
        self.b_copiar.configure(state="normal")
        self.b_pasta.configure(state="normal")
        self.b_conf.configure(state="normal" if (Path(r["raiz"]) / "conferencia.html").exists() else "disabled")

    def mostrar_prompt(self):
        if self.resultado and self.lista.curselection():
            tarefa = self.prompts[self.lista.curselection()[0]][1]
            self.texto.delete("1.0", "end")
            self.texto.insert("1.0", self.base + (f"\n\n{tarefa}" if tarefa else ""))

    def copiar(self):
        self.clipboard_clear()
        self.clipboard_append(self.texto.get("1.0", "end").strip())
        self.b_copiar.configure(text="Copiado!")
        self.after(1500, lambda: self.b_copiar.configure(text="Copiar prompt"))

    def abrir_pasta(self):
        os.startfile(Path(self.resultado["raiz"]) / motor.PASTA_ENVIO)

    def abrir_conferencia(self):
        os.startfile(Path(self.resultado["raiz"]) / "conferencia.html")

    def fechar(self):
        if self.thread and self.thread.is_alive():
            if not messagebox.askyesno("Conversor", "A conversão está em andamento. Parar e sair?\n"
                                                    "As páginas prontas ficam guardadas."):
                return
            self.parar.set()
            self.thread.join(60)
        self.destroy()


if __name__ == "__main__":
    freeze_support()
    if sys.argv[1:2] == ["--converter"]:  # sem janela: <exe> --converter <pdf> [máximo]
        motor.converter(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 10)
        sys.exit()
    App(sys.argv[1] if len(sys.argv) > 1 else "").mainloop()
