// Aba "Análises" do mapa: rankings de avenidas, ruas e bairros, e a posição do bairro de quem olha.
// Só soma o que já está público no mapa. O mapa_publico.py embute este arquivo na página: o robô republica a
// página mas não baixaria um arquivo à parte, que sumiria na primeira atualização.
(function (raiz) {
  const MIN_AVENIDA = 20, MIN_RUA = 10, MIN_LISA = 40;  // pedaços de 50 m, contando cada sentido (1 km, 500 m, 2 km)
  const MIN_PEDACOS = 40, MIN_RUAS = 5;                 // mesmo corte do resumo de bairro do mapa
  const CALCADA = 0.3;     // a partir disso de calçamento, a via vai para a lista à parte: treme mesmo sem defeito
  const CELULA = 0.003;    // ~300 m: pedaços de mesmo nome em células vizinhas são a mesma rua
  const VIA_PEQUENA = /^(Rua|Praça|Alameda|Travessa|Beco)\b/;

  const meio = (plano) => [(plano[0] + plano.at(-2)) / 2, (plano[1] + plano.at(-1)) / 2];
  const porcento = (parte, todo) => (todo ? Math.round(100 * parte / todo) : 0);
  const simples = (t) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().trim();

  function localizar(bairros, dentro) {
    const caixas = bairros.map(([, , , aneis]) => {
      const x = aneis.flatMap((a) => a.filter((_, i) => i % 2 === 0)), y = aneis.flatMap((a) => a.filter((_, i) => i % 2 === 1));
      return [Math.min(...x), Math.max(...x), Math.min(...y), Math.max(...y)];
    });
    return ([x, y]) => caixas.findIndex(([x0, x1, y0, y1], i) => x >= x0 && x <= x1 && y >= y0 && y <= y1 && dentro(x, y, bairros[i][3]));
  }

  // Há muita "Rua A" em BH: separa por nome E vizinhança, juntando as células que se tocam.
  function juntarVias(pedacos) {
    const porNome = new Map();
    for (const p of pedacos) if (p.nome) (porNome.get(p.nome) ?? porNome.set(p.nome, []).get(p.nome)).push(p);
    const vias = [];
    for (const lista of porNome.values()) {
      const celulas = new Map();
      for (const p of lista) {
        const chave = `${Math.floor(p.x / CELULA)},${Math.floor(p.y / CELULA)}`;
        (celulas.get(chave) ?? celulas.set(chave, []).get(chave)).push(p);
      }
      const vistas = new Set();
      for (const inicio of celulas.keys()) {
        if (vistas.has(inicio)) continue;
        const via = [], fila = [inicio];
        vistas.add(inicio);
        while (fila.length) {
          const [i, j] = fila.pop().split(",").map(Number);
          via.push(...celulas.get(`${i},${j}`));
          for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) {
            const vizinha = `${i + di},${j + dj}`;
            if (celulas.has(vizinha) && !vistas.has(vizinha)) { vistas.add(vizinha); fila.push(vizinha); }
          }
        }
        vias.push(via);
      }
    }
    return vias;
  }

  function resumirVia(via, ruim, bairros, mediana) {
    const vezes = new Map();
    for (const p of via) vezes.set(p.bairro, (vezes.get(p.bairro) ?? 0) + 1);
    const [[bairro]] = [...vezes].sort((a, b) => b[1] - a[1]);
    const pior = via.reduce((a, b) => (b.rms > a.rms ? b : a));
    return {
      nome: via[0].nome, bairro: bairros[bairro][0], varios: vezes.size > 1,
      pct: porcento(via.filter((p) => p.rms >= ruim).length, via.length), rms: mediana(via.map((p) => p.rms)),
      n: via.length, km: via.length * 5 / 100, uma: via.every((p) => p.conf === 0),
      calcada: via.filter((p) => p.calcamento).length / via.length, lon: pior.x, lat: pior.y,
    };
  }

  function resumirBairros(pedacos, buracos, bairros, ruim, onde, mediana) {
    const dados = bairros.map(([nome]) => ({ nome, rmses: [], ruas: new Set(), ruins: 0, solavancos: 0 }));
    for (const p of pedacos) {
      const b = dados[p.bairro];
      b.rmses.push(p.rms);
      b.ruas.add(p.nome);
      if (p.rms >= ruim) b.ruins++;
    }
    for (const [, , , lon, lat] of buracos) {
      const i = onde([lon, lat]);
      if (i >= 0) dados[i].solavancos++;
    }
    return dados.map((b, i) => {
      const n = b.rmses.length, km = n * 5 / 100, basta = n >= MIN_PEDACOS && b.ruas.size >= MIN_RUAS;
      return { nome: b.nome, km, basta, aneis: bairros[i][3], solavancos: b.solavancos, porKm: km ? b.solavancos / km : 0,
        pct: porcento(b.ruins, n), rms: n ? mediana(b.rmses) : null, posicao: null };
    });
  }

  function analisar(dados, bairros, { dentro, mediana }) {
    const onde = localizar(bairros, dentro), pedacos = [];
    for (const [nome, rms, conf, , plano, calcamento] of dados.ruas) {
      const [x, y] = meio(plano), bairro = onde([x, y]);
      if (bairro >= 0) pedacos.push({ nome: dados.nomes[nome], rms, conf, calcamento, x, y, bairro });  // só BH
    }
    const ruins = (lista) => porcento(lista.filter((p) => p.rms >= dados.ruim).length, lista.length);
    const vias = juntarVias(pedacos).map((v) => resumirVia(v, dados.ruim, bairros, mediana));
    const pior = (a, b) => b.pct - a.pct || b.rms - a.rms;
    const semCalcada = vias.filter((v) => v.calcada < CALCADA);
    const todos = resumirBairros(pedacos, dados.buracos, bairros, dados.ruim, onde, mediana);
    const medidos = todos.filter((b) => b.basta).sort(pior);
    medidos.forEach((b, i) => { b.posicao = i + 1; });
    return {
      pedacos: pedacos.length, km: pedacos.length * 5 / 100, ruinsPct: ruins(pedacos),
      umaPct: porcento(pedacos.filter((p) => p.conf === 0).length, pedacos.length),
      confiavelPct: porcento(pedacos.filter((p) => p.conf === 2).length, pedacos.length),  // 4 passagens ou mais
      piso: { asfalto: ruins(pedacos.filter((p) => !p.calcamento)), calcamento: ruins(pedacos.filter((p) => p.calcamento)) },
      avenidas: semCalcada.filter((v) => !VIA_PEQUENA.test(v.nome) && v.n >= MIN_AVENIDA).sort(pior),
      ruas: semCalcada.filter((v) => VIA_PEQUENA.test(v.nome) && v.n >= MIN_RUA).sort(pior),
      calcamento: vias.filter((v) => v.calcada >= CALCADA && v.n >= MIN_RUA).sort(pior),
      lisas: semCalcada.filter((v) => !VIA_PEQUENA.test(v.nome) && v.n >= MIN_LISA).sort((a, b) => a.pct - b.pct || a.rms - b.rms),
      bairros: medidos, todos,
    };
  }

  // começo do nome vale mais que o meio
  function acharBairro(r, texto) {
    const t = simples(texto);
    if (t.length < 3) return null;
    return r.todos.find((b) => simples(b.nome) === t) ?? r.todos.find((b) => simples(b.nome).startsWith(t))
      ?? r.todos.find((b) => simples(b.nome).includes(t)) ?? null;
  }
  const linkBairro = (nome) => `#analises/${encodeURIComponent(nome)}`;
  function lerAnalises(hash) {
    const achado = /^#analises(?:\/(.+))?$/.exec(hash);
    if (!achado) return null;
    try {
      return { bairro: achado[1] ? decodeURIComponent(achado[1]) : null };
    } catch {
      return null;  // link cortado no meio
    }
  }

  // ---------- tela ----------
  const novo = (tag, classe, texto) => {
    const e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto !== undefined) e.textContent = texto;
    return e;
  };
  const num = (v, casas = 0) => v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });

  function linha(titulo, detalhe, valor, aoTocar) {
    const li = novo("li"), botao = novo("button", "linha"), textos = novo("span", "textos");
    botao.type = "button";
    textos.append(novo("b", "", titulo), novo("small", "", detalhe));
    botao.append(textos, novo("strong", "", valor));
    botao.addEventListener("click", aoTocar);
    li.append(botao);
    return li;
  }
  function lista(titulo, explica, itens, fazer) {
    const sec = novo("section"), ol = novo("ol");
    sec.append(novo("h2", "", titulo), novo("p", "explica", explica));
    if (!itens.length) sec.append(novo("p", "explica", "Ainda não há medição suficiente."));
    ol.append(...itens.slice(0, 5).map(fazer));
    sec.append(ol);
    if (itens.length > 5) {
      const mais = novo("button", "mais", "Ver mais 10");
      mais.type = "button";
      mais.addEventListener("click", () => { ol.append(...itens.slice(5, 15).map(fazer)); mais.remove(); });
      sec.append(mais);
    }
    return sec;
  }

  function cartaoBairro(b, total, { verBairro, compartilhar }) {
    const c = novo("div", "cartao");
    c.append(novo("h3", "", b.nome));
    if (b.posicao) {
      c.append(novo("p", "posicao", `${b.posicao}º de ${total}`),
        novo("p", "", "entre os bairros com medição suficiente, do que mais sacode (1º) ao que menos sacode."),
        novo("p", "", `${b.pct}% do trecho medido sacode muito · ${num(b.km, 1)} km medidos · ${b.solavancos} solavanco${b.solavancos === 1 ? "" : "s"}`));
    } else {
      c.append(novo("p", "", b.km ? `Só ${num(b.km, 1)} km medidos: ainda é pouco para dar uma posição.` : "Nenhuma rua medida ainda."));
      const ajudar = novo("a", "botao forte", "Baixar o app e medir o meu bairro");
      ajudar.href = "/baixar";
      c.append(ajudar);
    }
    const ver = novo("button", "botao", "Ver no mapa"), mandar = novo("button", "botao", "Compartilhar");
    ver.type = mandar.type = "button";
    ver.addEventListener("click", () => verBairro(b));
    const frase = b.posicao ? `${b.nome}: ${b.posicao}º de ${total} bairros de BH em rua que sacode muito (até agora). E o seu?`
      : `${b.nome} quase não tem rua medida no Tremor BH. Ajuda a medir?`;
    mandar.addEventListener("click", () => compartilhar(frase, linkBairro(b.nome), mandar));
    c.append(ver, mandar);
    return c;
  }

  function buscaBairro(r, acoes) {
    const sec = novo("section", "busca-bairro"), campo = novo("input"), nomes = novo("datalist"), saida = novo("div");
    campo.type = "search";
    campo.placeholder = "Digite o seu bairro";
    campo.setAttribute("aria-label", "Digite o seu bairro");
    campo.setAttribute("list", "nomes-bairros");
    nomes.id = "nomes-bairros";
    nomes.append(...r.todos.map((b) => { const o = novo("option"); o.value = b.nome; return o; }));
    const mostrar = () => {
      const b = acharBairro(r, campo.value);
      saida.replaceChildren(...(b ? [cartaoBairro(b, r.bairros.length, acoes)] : campo.value.trim().length >= 3 ? [novo("p", "explica", "Não achei esse bairro.")] : []));
    };
    campo.addEventListener("input", mostrar);
    sec.append(novo("h2", "", "E o seu bairro?"), campo, nomes, saida);
    sec.abrir = (nome) => { campo.value = nome; mostrar(); sec.scrollIntoView(); };
    return sec;
  }

  /** Preenche a caixa e devolve { abrirBairro(nome) }. acoes = { verRua(via), verBairro(bairro), compartilhar(texto, hash, botao) } */
  function montar(caixa, r, acoes) {
    const via = (v) => linha(v.nome, `${v.bairro}${v.varios ? " e outros" : ""} · ${num(v.km, 1)} km medidos${v.uma ? " · uma vez só" : ""}`, `${v.pct}%`, () => acoes.verRua(v));
    const bairro = (b) => linha(b.nome, `${num(b.km, 1)} km medidos`, `${b.pct}%`, () => acoes.verBairro(b));
    const busca = buscaBairro(r, acoes);
    const resumo = novo("p", "resumo", `${num(r.km)} km medidos dentro de BH, contando cada sentido. ${r.ruinsPct}% sacode muito.`);
    const aviso = novo("p", "explica", `É um retrato parcial: ${r.umaPct}% dos pedaços foram medidos uma vez só e só ${r.confiavelPct}% já têm as 4 passagens que dão confiança. A amostra é por onde os motoristas passaram, não a cidade toda. Os números mudam conforme mais gente mede.`);
    const piso = novo("p", "explica", `No asfalto, ${r.piso.asfalto}% do trecho sacode muito; no calçamento, ${r.piso.calcamento}%. Por isso as ruas de calçamento têm lista própria (o piso vem do cadastro da prefeitura, que é antigo).`);
    const solavancos = r.bairros.filter((b) => b.solavancos >= 3).sort((a, b) => b.porKm - a.porKm);
    caixa.replaceChildren(resumo, aviso, busca,
      lista("Avenidas e rodovias que mais sacodem", "Parte do trecho medido que sacode muito. A partir de 1 km medido.", r.avenidas, via),
      lista("Ruas que mais sacodem", "A partir de 500 m medidos.", r.ruas, via),
      lista("Bairros que mais sacodem", `${r.bairros.length} bairros têm medição suficiente (2 km em pelo menos 5 ruas).`, r.bairros, bairro),
      lista("Bairros com mais solavancos", "Pancadas isoladas por km medido. Pode ser buraco, bueiro ou remendo.", solavancos,
        (b) => linha(b.nome, `${b.solavancos} em ${num(b.km, 1)} km`, `${num(b.porKm, 1)}/km`, () => acoes.verBairro(b))),
      lista("Ruas de calçamento que mais sacodem", "Calçamento treme mais que asfalto mesmo sem defeito.", r.calcamento, via),
      lista("Avenidas e rodovias mais lisas", "A partir de 2 km medidos.", r.lisas, via),
      lista("Os bairros mais lisos", "Menor parte do trecho medido sacudindo muito.", [...r.bairros].reverse(), bairro),
      piso);
    return { abrirBairro: busca.abrir };
  }

  const api = { analisar, acharBairro, linkBairro, lerAnalises, montar };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else raiz.Analises = api;
})(globalThis);
