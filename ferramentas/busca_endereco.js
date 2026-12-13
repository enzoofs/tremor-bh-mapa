// Busca de endereço offline do mapa 3D. O mapa_tremor_3d.py embute este arquivo no HTML.
// Entrada: base do enderecos.py. Nada do que é digitado sai do computador.
(function (raiz) {
  const ESCALA = 1e5;
  const MAX_RESULTADOS = 6;
  const TIPOS = new Set(["rua", "avenida", "praca", "alameda", "travessa", "rodovia", "estrada", "beco", "viaduto", "largo"]);
  const IGNORAR = new Set(["de", "da", "do", "das", "dos", "e", "mg", "minas", "gerais", "brasil", "no", "numero"]);
  const ABREVIACOES = {
    r: "rua", av: "avenida", ave: "avenida", pc: "praca", pca: "praca", al: "alameda", tv: "travessa", trav: "travessa",
    rod: "rodovia", est: "estrada", bc: "beco", dr: "doutor", dra: "doutora", prof: "professor", profa: "professora",
    sta: "santa", sto: "santo", cel: "coronel", pres: "presidente", gov: "governador", eng: "engenheiro", pe: "padre",
    gal: "general", cap: "capitao", sen: "senador", dep: "deputado", des: "desembargador", min: "ministro", vl: "vila", jd: "jardim",
  };
  // Aproxima grafias: Tereza/Teresa, Luiz/Luis, Mello/Melo, Thomaz/Tomas
  const aproximar = (p) => p.replace(/ph/g, "f").replace(/th/g, "t").replace(/z/g, "s").replace(/y/g, "i").replace(/([a-z])\1/g, "$1");
  const palavras = (texto) => texto
    .replace(/\b\d{5}-?\d{3}\b/g, " ")  // CEP não ajuda a achar a rua
    .normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .split(/[^a-z0-9]+/).filter(Boolean)
    .map((p) => ABREVIACOES[p] ?? p).filter((p) => !IGNORAR.has(p));

  function numeros(rua) {
    const out = [];
    let [num, lat, lon] = [0, 0, 0];
    for (let i = 0; i < rua.p.length; i += 3) {
      num += rua.p[i]; lat += rua.p[i + 1]; lon += rua.p[i + 2];
      out.push({ num, lat: lat / ESCALA, lon: lon / ESCALA });
    }
    return out;
  }

  // Compara cada palavra digitada com o nome da rua, o bairro e a cidade. Devolve null se alguma sobrar.
  function pontuar(rua, termos) {
    const livres = [...rua.nome];
    let pontos = 0, acertos = 0, pedido = null;
    for (const t of termos) {
      const numerico = /^\d+$/.test(t);
      const igual = livres.indexOf(t);
      const i = igual >= 0 || numerico ? igual : livres.findIndex((p) => p.startsWith(t));
      if (i >= 0) {
        livres.splice(i, 1);
        pontos += igual >= 0 ? 10 : 6;
        acertos++;
      } else if (rua.tipos.includes(t)) pontos += 4;
      else if (numerico) pedido ??= Number(t);
      else if (TIPOS.has(t)) pontos -= 4;  // pediu avenida e esta é rua: aceita, mas fica para trás
      else if (rua.lugar.some((p) => p.startsWith(t))) pontos += 3;
      else return null;
    }
    return acertos ? { pontos: pontos - 3 * livres.length, pedido } : null;
  }

  function criarBusca(base) {
    const indice = base.map((rua) => {
      const todas = palavras(rua.n).map(aproximar);
      return { rua, tipos: todas.filter((p) => TIPOS.has(p)), nome: todas.filter((p) => !TIPOS.has(p)),
        lugar: palavras(`${rua.b} ${rua.c}`).map(aproximar) };
    });
    return function buscar(texto) {
      const termos = palavras(texto).map(aproximar);
      if (!termos.some((t) => t.length >= 2 && !TIPOS.has(t))) return [];
      return indice
        .map((item) => ({ item, r: pontuar(item, termos) }))
        .filter(({ r }) => r)
        .map(({ item: { rua }, r }) => ({ rua, pedido: r.pedido, pontos: r.pontos + Math.min(2, rua.p.length / 600) }))
        .sort((a, b) => b.pontos - a.pontos)
        .slice(0, 500)  // limite folgado: há centenas de "Rua Um", e o número é que decide
        .map(({ rua, pedido, pontos }) => {
          const lista = numeros(rua);
          const alvo = pedido === null ? lista[lista.length >> 1]
            : lista.reduce((m, p) => (Math.abs(p.num - pedido) < Math.abs(m.num - pedido) ? p : m));
          const longe = pedido === null ? 0 : Math.abs(alvo.num - pedido);
          return { rua: rua.n, bairro: rua.b, cidade: rua.c, pedido, numero: pedido === null ? null : alvo.num, exato: longe === 0,
            lat: alvo.lat, lon: alvo.lon, pontos: pontos - (longe ? 2 + Math.min(5, longe / 50) : 0) };
        })
        .sort((a, b) => b.pontos - a.pontos)
        .slice(0, MAX_RESULTADOS);
    };
  }

  if (typeof module !== "undefined" && module.exports) module.exports = { criarBusca };
  else raiz.criarBusca = criarBusca;
})(globalThis);
