// Roda com: node --test ferramentas/testes/link_rua.test.js
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

// as funções ficam dentro da página; o teste usa exatamente o trecho que vai para o ar
const html = fs.readFileSync(path.join(__dirname, "..", "mapa_publico.html"), "utf8");
const trecho = html.match(/\/\/ <link>([\s\S]*?)\/\/ <\/link>/)?.[1] ?? "";
const { fazerLink, lerLink } = new Function(`${trecho}; return { fazerLink, lerLink };`)();

test("link de tremor vai e volta", () => {
  const link = fazerLink({ lat: -19.9321049, lon: -43.9412, modo: "tremor", quando: 0 });
  assert.equal(link, "#tremor/-19.93210/-43.94120");
  assert.deepEqual(lerLink(link), { modo: "tremor", lat: -19.9321, lon: -43.9412, quando: null });
});

test("link de lentidão guarda o horário", () => {
  const link = fazerLink({ lat: -19.93, lon: -43.94, modo: "lentidao", quando: 2 });
  assert.equal(link, "#lentidao/-19.93000/-43.94000/2");
  assert.equal(lerLink(link).quando, 2);
});

test("link estragado ou fora da região é ignorado", () => {
  for (const ruim of ["", "#", "#tremor", "#outro/-19.93/-43.94", "#tremor/abc/-43.94", "#tremor/-23.55/-46.63",
    "#tremor/-19.93/-43.94/<b>", "#lentidao/-19.93/-43.94", "#tremor/-19.93/-43.94/1"]) assert.equal(lerLink(ruim), null, ruim);
});
