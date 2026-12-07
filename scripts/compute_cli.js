// Uso: node scripts/compute_cli.js <data.json> < filtros.json  -> JSON {nome: modelo}
const fs = require('fs'), path = require('path');
const C = require(path.join(__dirname, '..', 'site', 'compute.js'));
const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = {};
for (const [k, f0] of Object.entries(cases)) {
  const f = f0.preset ? Object.assign({}, f0, C.preset(data, f0.preset)) : f0;
  out[k] = C.compute(data, f);
}
process.stdout.write(JSON.stringify(out));
