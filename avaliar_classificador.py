# -*- coding: utf-8 -*-
"""
avaliar_classificador.py
------------------------
Avalia o chatbot com o conjunto de mensagens de teste e calcula:
  - acerto global (como na Tabela de comparação do artigo);
  - precisão, revocação e F1 por intenção;
  - matriz de confusão;
  - lista das mensagens erradas (para a análise de erros).

Roda os DOIS modos (palavras-chave e PLN) e, se você pedir, vários limiares.

COMO USAR
  1. Copie este arquivo para a pasta  ifsc_bot_piloto  (a mesma onde estão
     app.py, bot.py e a pasta nlu).
  2. Crie, na mesma pasta, um arquivo  mensagens_teste.csv  com duas colunas:
         mensagem;esperado
         quero trancar minha matricula;1.1
         qual a senha do wifi do campus?;fora_de_escopo
     (use ponto e vírgula; o Excel e o LibreOffice salvam assim em "CSV")
  3. No terminal, dentro da pasta ifsc_bot_piloto:
         python avaliar_classificador.py
     ou, para comparar limiares:
         python avaliar_classificador.py --limiares 0.20 0.30 0.40

VALORES VÁLIDOS NA COLUNA "esperado"
     1.1  justificativa_ausencia  1.2  1.3  2  3  4
     cortesia          (vale para qualquer saudação, agradecimento ou despedida)
     fora_de_escopo    (a resposta correta é devolver o menu)

OBSERVAÇÃO: o script não altera o banco de dados nem o painel. Ele só chama
bot.process_message, como o chat faz, com um usuário novo para cada mensagem.
"""

import argparse
import csv
import os
import sys
import uuid
from collections import Counter, defaultdict

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import bot  # noqa: E402
from nlu import classifier  # noqa: E402

FORA = "fora_de_escopo"
CORTESIA = "cortesia"
ROTULOS_VALIDOS = {"1.1", "justificativa_ausencia", "1.2", "1.3", "2", "3", "4", CORTESIA, FORA}
NOMES = {
    "1.1": "1.1 Requerimento",
    "justificativa_ausencia": "Justificativa de ausência",
    "1.2": "1.2 Cursos ofertados",
    "1.3": "1.3 Inscrições em aberto",
    "2": "2 CERE",
    "3": "3 Assistência estudantil",
    "4": "4 Falar com atendente",
    CORTESIA: "Cortesia",
    FORA: "Fora de escopo",
}
ORDEM = ["1.1", "justificativa_ausencia", "1.2", "1.3", "2", "3", "4", CORTESIA, FORA]


def normalizar_rotulo(intent):
    """Converte a intenção devolvida pelo bot para os rótulos do teste."""
    if intent is None or intent == bot.INTENCAO_NAO_ENTENDIDA:
        return FORA
    if intent.startswith(("saudacao", "agradecimento", "despedida")):
        return CORTESIA
    return intent


def ler_mensagens(caminho):
    with open(caminho, encoding="utf-8-sig", newline="") as f:
        amostra = f.read(2048)
        f.seek(0)
        sep = ";" if amostra.count(";") >= amostra.count(",") else ","
        leitor = csv.DictReader(f, delimiter=sep)
        campos = [c.strip().lower() for c in (leitor.fieldnames or [])]
        if "mensagem" not in campos or "esperado" not in campos:
            sys.exit("ERRO: o CSV precisa ter as colunas 'mensagem' e 'esperado'.")
        dados = []
        for i, linha in enumerate(leitor, start=2):
            linha = {k.strip().lower(): (v or "").strip() for k, v in linha.items() if k}
            msg, esp = linha["mensagem"], linha["esperado"]
            if not msg:
                continue
            if esp not in ROTULOS_VALIDOS:
                sys.exit(f"ERRO na linha {i}: esperado='{esp}' não é válido. "
                         f"Use um destes: {sorted(ROTULOS_VALIDOS)}")
            dados.append((msg, esp))
    return dados


def rodar(dados, usar_pln):
    """Devolve lista de (mensagem, esperado, obtido, confianca)."""
    resultados = []
    for msg, esp in dados:
        uid = "avaliacao-" + uuid.uuid4().hex  # usuário novo, começa no menu principal
        r = bot.process_message(uid, msg, usar_pln=usar_pln)
        resultados.append((msg, esp, normalizar_rotulo(r["intent"]), r.get("confidence")))
    return resultados


def metricas(resultados):
    n = len(resultados)
    acertos = sum(1 for _, e, o, _ in resultados if e == o)
    tp, fp, fn = Counter(), Counter(), Counter()
    total = Counter()
    for _, e, o, _ in resultados:
        total[e] += 1
        if e == o:
            tp[e] += 1
        else:
            fp[o] += 1   # o sistema disse "o", mas não era
            fn[e] += 1   # era "e", mas o sistema não reconheceu
    linhas = []
    for r in ORDEM:
        if total[r] == 0 and fp[r] == 0:
            continue
        p = tp[r] / (tp[r] + fp[r]) if (tp[r] + fp[r]) else 0.0
        rev = tp[r] / (tp[r] + fn[r]) if (tp[r] + fn[r]) else 0.0
        f1 = 2 * p * rev / (p + rev) if (p + rev) else 0.0
        linhas.append((r, total[r], tp[r], fp[r], fn[r], p, rev, f1))
    macro = [sum(x[i] for x in linhas) / len(linhas) for i in (5, 6, 7)] if linhas else [0, 0, 0]
    return n, acertos, linhas, macro


def matriz(resultados):
    m = defaultdict(Counter)
    for _, e, o, _ in resultados:
        m[e][o] += 1
    return m


def pct(x):
    return f"{100 * x:.1f}".replace(".", ",") + "%"


def imprimir(titulo, resultados):
    n, acertos, linhas, macro = metricas(resultados)
    print("\n" + "=" * 78)
    print(titulo)
    print("=" * 78)
    print(f"Acerto global: {acertos}/{n} ({pct(acertos / n)})\n")
    print(f"{'Intenção':<28}{'Total':>6}{'VP':>5}{'FP':>5}{'FN':>5}{'Precisão':>11}{'Revoc.':>10}{'F1':>8}")
    for r, tot, vp, fp, fn, p, rev, f1 in linhas:
        print(f"{NOMES[r]:<28}{tot:>6}{vp:>5}{fp:>5}{fn:>5}{pct(p):>11}{pct(rev):>10}{pct(f1):>8}")
    print(f"{'Média (macro)':<28}{'':>6}{'':>5}{'':>5}{'':>5}{pct(macro[0]):>11}{pct(macro[1]):>10}{pct(macro[2]):>8}")
    print("\nVP = acertos | FP = o sistema respondeu esta intenção sem ser ela | "
          "FN = era esta intenção e o sistema não reconheceu")
    print("Em 'Fora de escopo', FP significa: o sistema devolveu o menu quando devia ter respondido uma intenção.")
    # falsos positivos em "fora de escopo": o ponto que a banca apontou
    indevidas = [(m, o) for m, e, o, _ in resultados if e == FORA and o != FORA]
    print(f"\nPerguntas fora de escopo respondidas indevidamente: {len(indevidas)} "
          f"de {sum(1 for _, e, _, _ in resultados if e == FORA)}")
    for m, o in indevidas:
        print(f"   - \"{m}\"  ->  {NOMES.get(o, o)}")
    m = matriz(resultados)
    cols = [r for r in ORDEM if any(m[e][r] for e in m) or r in m]
    print("\nMatriz de confusão (linha = esperado, coluna = obtido):")
    cab = "".join(f"{r[:7]:>9}" for r in cols)
    print(f"{'':<12}{cab}")
    for e in cols:
        if e in m:
            print(f"{e[:11]:<12}" + "".join(f"{m[e][o]:>9}" for o in cols))


def pl(x):
    """Percentual formatado para LaTeX (com \\% escapado)."""
    return pct(x).replace("%", "\\%")


def latex(titulo_tab, resultados, legenda, rotulo):
    n, acertos, linhas, macro = metricas(resultados)
    out = ["\\begin{table}[H]", "  \\centering", "  \\small",
           "  \\begin{tabular}{|l|c|c|c|c|}", "    \\hline",
           "    \\textbf{Intenção} & \\textbf{Total} & \\textbf{Precisão} & \\textbf{Revocação} & \\textbf{F1} \\\\ \\hline"]
    for r, tot, vp, fp, fn, p, rev, f1 in linhas:
        out.append("    " + NOMES[r] + " & " + str(tot) + " & " + pl(p) + " & " + pl(rev) + " & " + pl(f1) + " \\\\ \\hline")
    out.append("    \\textbf{Média (macro)} & " + str(n) + " & \\textbf{" + pl(macro[0]) + "} & \\textbf{"
               + pl(macro[1]) + "} & \\textbf{" + pl(macro[2]) + "} \\\\ \\hline")
    out += ["  \\end{tabular}", "  \\caption{" + legenda + "}", "  \\label{" + rotulo + "}", "\\end{table}"]
    return "\n".join(out)


def salvar_erros(caminho, resultados):
    with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["mensagem", "esperado", "obtido", "confianca"])
        for m, e, o, c in resultados:
            if e != o:
                w.writerow([m, e, o, "" if c is None else f"{c:.4f}"])


def main():
    ap = argparse.ArgumentParser(description="Avalia o chatbot com o conjunto de teste.")
    ap.add_argument("--arquivo", default=os.path.join(AQUI, "mensagens_teste.csv"))
    ap.add_argument("--limiares", nargs="*", type=float, default=[classifier.CONFIDENCE_THRESHOLD],
                    help="limiares de similaridade a testar (padrão: o do código, 0.30)")
    args = ap.parse_args()

    if not os.path.exists(args.arquivo):
        sys.exit(f"ERRO: não achei {args.arquivo}. Crie o CSV (veja as instruções no topo do script).")
    dados = ler_mensagens(args.arquivo)
    print(f"{len(dados)} mensagens lidas de {os.path.basename(args.arquivo)}.")

    original = classifier.CONFIDENCE_THRESHOLD
    try:
        palavras = rodar(dados, usar_pln=False)
        imprimir("MODO SÓ PALAVRAS-CHAVE", palavras)
        salvar_erros(os.path.join(AQUI, "erros_palavras_chave.csv"), palavras)

        resumo = []
        for lim in args.limiares:
            classifier.CONFIDENCE_THRESHOLD = lim
            pln = rodar(dados, usar_pln=True)
            imprimir(f"MODO COM PLN (limiar {str(lim).replace('.', ',')})", pln)
            n, ac, _, macro = metricas(pln)
            resumo.append((lim, ac, n, macro))
            tag = f"{lim:.2f}".replace(".", "")
            salvar_erros(os.path.join(AQUI, f"erros_pln_{tag}.csv"), pln)
    finally:
        classifier.CONFIDENCE_THRESHOLD = original

    if len(resumo) > 1:
        print("\n" + "=" * 78)
        print("COMPARAÇÃO DE LIMIARES")
        print("=" * 78)
        print(f"{'Limiar':>8}{'Acerto':>12}{'Precisão média':>18}{'Revocação média':>18}")
        for lim, ac, n, macro in resumo:
            print(f"{str(lim).replace('.', ','):>8}{f'{ac}/{n} ({pct(ac / n)})':>20}"
                  f"{pct(macro[0]):>12}{pct(macro[1]):>18}")

    # tabela pronta para colar no artigo (modo PLN, limiar do código)
    classifier.CONFIDENCE_THRESHOLD = original
    final = rodar(dados, usar_pln=True)
    trecho = latex("", final,
                   f"Precisão, revocação e F1 por intenção no modo com PLN (limiar = "
                   f"{str(original).replace('.', ',')})", "tab:precisao_revocacao")
    caminho_tex = os.path.join(AQUI, "tabela_precisao_revocacao.tex")
    with open(caminho_tex, "w", encoding="utf-8") as f:
        f.write(trecho + "\n")
    print(f"\nArquivos gerados em {AQUI}:")
    print("  - erros_palavras_chave.csv / erros_pln_XX.csv (mensagens erradas, para a análise de erros)")
    print("  - tabela_precisao_revocacao.tex (tabela pronta para colar no artigo)")


if __name__ == "__main__":
    main()
