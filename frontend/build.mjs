import { copyFileSync, mkdirSync, readFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const source = new URL('./src/', import.meta.url);
const destination = new URL('./dist/', import.meta.url);
const check = spawnSync(process.execPath, ['--check', fileURLToPath(new URL('app.js', source))], { stdio: 'inherit' });
if (check.status !== 0) process.exit(check.status ?? 1);

const index = readFileSync(new URL('index.html', source), 'utf8');
for (const asset of ['app.js', 'styles.css']) {
  if (!index.includes(`"/${asset}"`)) throw new Error(`index.html does not load ${asset}`);
}
mkdirSync(destination, { recursive: true });
for (const asset of ['index.html', 'app.js', 'styles.css']) {
  copyFileSync(new URL(asset, source), new URL(asset, destination));
}
console.log('Production frontend built: frontend/dist/ (HTML, JavaScript and CSS)');
