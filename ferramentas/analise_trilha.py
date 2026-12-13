"""Análise de trânsito e ladeiras a partir da trilha bruta do Na Régua.

Lê os arquivos trilha/*.tsv (1 linha por minuto, GPS 1 Hz + barômetro) e gera:
  - resumo no terminal (lentidão classificada, ladeiras);
  - um mapa HTML (Leaflet) com velocidade, paradas classificadas e ladeiras.

Uso: python3 -I analise_trilha.py <pasta trilha> <saida.html>
"""
import json
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

LENTO_KMH = 15        # abaixo disso o tremor não mede: é aqui que mora o trânsito
PARADO_KMH = 2        # velocidade de GPS abaixo disso = carro parado
BURACO_S = 30         # intervalo sem ponto maior que isso quebra a sequência
ACC_MAX_M = 25        # descarta fix com precisão pior que isso
JANELA_LADEIRA_M = 80 # distância usada para medir a inclinação
LADEIRA_MIN = 0.06    # 6% de inclinação já é ladeira perceptível


def carregar(pasta):
    """Devolve a lista de pontos (t_ms, lat, lon, kmh, rumo, acc, alt, hpa) ordenada."""
    pts = []
    for arq in sorted(Path(pasta).glob("*.tsv")):
        for linha in arq.read_text().splitlines():
            t, js = linha.split("\t", 1)
            for p in json.loads(js)["p"]:
                pts.append((int(t) + p[0], *p[1:]))
    pts.sort()
    return [p for p in pts if p[5] <= ACC_MAX_M]


def dist_m(a, b):
    """Distância em metros entre dois pontos (haversine)."""
    la1, lo1, la2, lo2 = map(math.radians, (a[1], a[2], b[1], b[2]))
    x = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(x))


def altitude_barometro(pts):
    """Altitude relativa pelo barômetro, suavizada com mediana de 5 s."""
    def alt(hpa):
        return 44330 * (1 - (hpa / 1013.25) ** (1 / 5.255))
    brutas = [alt(p[7]) if p[7] else None for p in pts]
    suaves = []
    for i in range(len(brutas)):
        viz = sorted(v for v in brutas[max(0, i - 2):i + 3] if v is not None)
        suaves.append(viz[len(viz) // 2] if viz else None)
    return suaves


def episodios_lentos(pts):
    """Sequências contínuas abaixo de 15 km/h, com métricas para classificar."""
    eps, atual = [], []
    for a, b in zip(pts, pts[1:] + [None]):
        if a[3] < LENTO_KMH:
            atual.append(a)
        fecha = b is None or b[3] >= LENTO_KMH or (b[0] - a[0]) / 1000 > BURACO_S
        if fecha and atual:
            eps.append(medir(atual))
            atual = []
    return [e for e in eps if e["dur"] >= 10]


def paradas_longas(pts, raio=50, minimo_s=240):
    """Detecta onde o carro ficou >= 4 min sem sair de um raio de 50 m (estacionado).

    Devolve (lista de trechos, conjunto de índices dentro deles). O GPS parado
    oscila e até inventa picos de velocidade; pela posição isso não engana.
    """
    trechos, dentro, i, n = [], set(), 0, len(pts)
    while i < n:
        j = i + 1
        while j < n and dist_m(pts[i], pts[j]) < raio and (pts[j][0] - pts[j - 1][0]) / 1000 <= BURACO_S * 20:
            j += 1
        if (pts[j - 1][0] - pts[i][0]) / 1000 >= minimo_s:
            trechos.append(pts[i:j])
            dentro.update(range(i, j))
            i = j
        else:
            i += 1
    return trechos, dentro


def juntar_anda_e_para(pts):
    """Junta trechos lentos separados por arrancadas curtas (< 40 s acima de 15 km/h).

    No anda-e-para (ex.: Amazonas às 18h) o carro passa de 15 km/h entre um
    semáforo e outro; sem juntar, cada pedaço pareceria uma parada isolada.
    """
    estac, dentro = paradas_longas(pts)
    blocos, atual, rapido_desde = [], [], None
    for k, (a, b) in enumerate(zip(pts, pts[1:] + [None])):
        if k in dentro:
            if atual:  # chegou numa parada longa: fecha o bloco de trânsito
                blocos.append(atual)
            atual, rapido_desde = [], None
            continue
        if a[3] < LENTO_KMH:
            rapido_desde = None
        elif rapido_desde is None:
            rapido_desde = a[0]
        atual.append(a)
        quebra = b is None or (b[0] - a[0]) / 1000 > BURACO_S or \
            (rapido_desde is not None and (a[0] - rapido_desde) / 1000 > 40)
        if quebra:
            blocos.append(atual)
            atual, rapido_desde = [], None
    if atual:
        blocos.append(atual)
    eps = []
    for bl in blocos:
        lentos = [i for i, p in enumerate(bl) if p[3] < LENTO_KMH]
        if lentos:  # recorta as pontas rápidas: do 1º ao último ponto lento
            seq = bl[lentos[0]:lentos[-1] + 1]
            if (seq[-1][0] - seq[0][0]) / 1000 >= 10:
                eps.append(medir(seq))
    for seq in estac:
        e = medir(seq)
        e["forcado"] = "estacionado"
        eps.append(e)
    return sorted(eps, key=lambda e: e["ini"])


def medir(seq):
    dur = (seq[-1][0] - seq[0][0]) / 1000 + 1
    # distância pela velocidade (o GPS parado "passeia" e inflaria a distância)
    andou = sum(p[3] / 3.6 for p in seq)
    parado = sum(1 for p in seq if p[3] < PARADO_KMH)
    # quantas vezes parou e voltou a andar (anda-e-para)
    paradas, estava = 0, False
    for p in seq:
        agora = p[3] < PARADO_KMH
        paradas += agora and not estava
        estava = agora
    meio = seq[len(seq) // 2]
    # deslocamento real: o maior afastamento do ponto inicial (GPS parado oscila
    # algumas dezenas de metros, mas não se afasta de verdade)
    desloc = max(dist_m(seq[0], p) for p in seq[:: max(1, len(seq) // 200)] + [seq[-1]])
    return {"ini": seq[0][0], "dur": dur, "andou": andou, "parado": parado, "desloc": desloc,
            "paradas": paradas, "lat": meio[1], "lon": meio[2],
            "linha": [(p[1], p[2]) for p in seq[:: max(1, len(seq) // 40)]]}


def classificar(e):
    """Separa trânsito de carro estacionado juntando duração, distância e ritmo."""
    if e.get("forcado"):
        return e["forcado"]
    media = e["andou"] / e["dur"] * 3.6  # km/h médio do bloco inteiro
    if e["desloc"] >= 150 and e["dur"] >= 60 and media < 12:
        return "congestionamento" if e["paradas"] >= 2 else "lento"
    if e["desloc"] >= 150:
        return "fluxo"  # anda-e-para normal de cidade, média acima de 12 km/h
    if e["parado"] >= 10 and e["dur"] <= 240:
        return "semaforo"  # parada única e curta: semáforo, conversão ou embarque
    return "manobra"


def trechos_velocidade(pts):
    """Polilinhas por faixa de velocidade (só onde o carro anda)."""
    faixas = [(5, "#7f1d1d"), (15, "#dc2626"), (25, "#f59e0b"), (40, "#facc15"), (999, "#22c55e")]
    def cor(kmh):
        return next(c for lim, c in faixas if kmh < lim)
    out, atual, cor_atual = [], [], None
    for a, b in zip(pts, pts[1:]):
        if (b[0] - a[0]) / 1000 > BURACO_S or (a[3] < PARADO_KMH and b[3] < PARADO_KMH):
            if len(atual) > 1:
                out.append({"c": cor_atual, "l": atual})
            atual, cor_atual = [], None
            continue
        c = cor((a[3] + b[3]) / 2)
        if c != cor_atual:
            if len(atual) > 1:
                out.append({"c": cor_atual, "l": atual})
            atual = atual[-1:] if atual else []
            cor_atual = c
        if not atual:
            atual.append((round(a[1], 5), round(a[2], 5)))
        atual.append((round(b[1], 5), round(b[2], 5)))
    if len(atual) > 1:
        out.append({"c": cor_atual, "l": atual})
    return out


def ladeiras(pts, alts):
    """Inclinação a cada ~80 m rodados acima de 10 km/h, pelo barômetro."""
    out, ini, rodado = [], 0, 0.0
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        if (b[0] - a[0]) / 1000 > 3 or b[3] < 10 or alts[i] is None or alts[ini] is None:
            ini, rodado = i, 0.0
            continue
        rodado += dist_m(a, b)
        if rodado >= JANELA_LADEIRA_M:
            incl = (alts[i] - alts[ini]) / rodado
            if abs(incl) >= LADEIRA_MIN and abs(incl) < 0.30:  # >30% é ruído
                out.append({"g": round(incl * 100, 1),
                            "l": [(pts[j][1], pts[j][2]) for j in range(ini, i + 1, 3)] + [(b[1], b[2])]})
            ini, rodado = i, 0.0
    return out


def resumo(pts, eps, lad):
    km = sum(dist_m(a, b) for a, b in zip(pts, pts[1:]) if (b[0] - a[0]) / 1000 <= BURACO_S and b[3] >= PARADO_KMH) / 1000
    h = lambda t: datetime.fromtimestamp(t / 1000).strftime("%H:%M")
    print(f"Trilha: {h(pts[0][0])} a {h(pts[-1][0])}, {len(pts)} pontos, {km:.0f} km rodados")
    por = defaultdict(lambda: [0, 0.0])
    for e in eps:
        por[e["tipo"]][0] += 1
        por[e["tipo"]][1] += e["dur"]
    for tipo, (n, s) in sorted(por.items(), key=lambda x: -x[1][1]):
        print(f"  {tipo:17s} {n:4d} episódios, {s / 60:6.0f} min")
    hora = defaultdict(float)
    for e in eps:
        if e["tipo"] in ("congestionamento", "lento"):
            hora[datetime.fromtimestamp(e["ini"] / 1000).hour] += e["dur"] / 60
    print("  hora   km  vel.média(andando)  %tempo<15km/h (sem estacionado)")
    parado_est = set()
    for e in eps:
        if e["tipo"] == "estacionado":
            parado_est.add((e["ini"], e["ini"] + e["dur"] * 1000))
    est = lambda t: any(a <= t <= b for a, b in parado_est)
    por_h = defaultdict(lambda: [0.0, 0, 0])
    for a, b in zip(pts, pts[1:]):
        if (b[0] - a[0]) / 1000 > BURACO_S or est(a[0]):
            continue
        x = por_h[datetime.fromtimestamp(a[0] / 1000).hour]
        x[0] += dist_m(a, b) if b[3] >= PARADO_KMH else 0
        x[1] += 1
        x[2] += a[3] < LENTO_KMH
    for hh, (m, n, lento) in sorted(por_h.items()):
        if m > 1000:
            print(f"  {hh:02d}h {m / 1000:5.1f} {m / 1000 / max(1, (n - lento)) * 3600:8.0f} km/h {100 * lento / n:12.0f}%")
    print("  trânsito (min) por hora:", {k: round(v) for k, v in sorted(hora.items())})
    print("  piores trânsitos:")
    for e in sorted((e for e in eps if e["tipo"] == "congestionamento"), key=lambda e: -e["dur"])[:8]:
        print(f"    {h(e['ini'])} {e['dur'] / 60:4.1f} min, {e['desloc']:4.0f} m, {e['andou'] / e['dur'] * 3.6:4.1f} km/h, {e['paradas']} paradas  ({e['lat']:.5f},{e['lon']:.5f})")
    sobe = sorted(lad, key=lambda x: -abs(x["g"]))[:8]
    print(f"  ladeiras ≥6%: {len(lad)} trechos de ~80 m; mais íngremes:",
          [(x["g"], round(x["l"][0][0], 4), round(x["l"][0][1], 4)) for x in sobe])


def main(pasta, saida):
    pts = carregar(pasta)
    alts = altitude_barometro(pts)
    eps = juntar_anda_e_para(pts)
    for e in eps:
        e["tipo"] = classificar(e)
    lad = ladeiras(pts, alts)
    resumo(pts, eps, lad)
    dados = {
        "vel": trechos_velocidade(pts),
        "eps": [{k: e[k] for k in ("tipo", "dur", "desloc", "paradas", "lat", "lon", "linha")}
                | {"h": datetime.fromtimestamp(e["ini"] / 1000).strftime("%H:%M")} for e in eps],
        "lad": lad,
    }
    modelo = (Path(__file__).parent / "analise_trilha.html").read_text()
    Path(saida).write_text(modelo.replace("/*DADOS*/null", json.dumps(dados, separators=(",", ":"))))
    print("Mapa:", saida)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
