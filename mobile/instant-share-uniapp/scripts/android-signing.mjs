/*
 * Purpose: Keep a stable local Android signing identity available for DCloud AppKey registration.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
import { X509Certificate, createHash, randomBytes } from 'node:crypto';
import { chmodSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const projectDirectory = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const signingDirectory = resolve(
  process.env.SNAPGET_ANDROID_SIGNING_DIR || join(projectDirectory, 'native/android/signing.local'),
);
const keystorePath = join(signingDirectory, 'snapget.keystore');
const passwordPath = join(signingDirectory, 'password.txt');
const certificatePath = join(signingDirectory, 'snapget-certificate.pem');
const keyAlias = 'snapget';
const action = process.argv[2] || 'info';

function runKeytool(argumentsList) {
  const result = spawnSync('keytool', argumentsList, { encoding: 'utf8' });
  if (result.error) {
    throw new Error(`Cannot run keytool: ${result.error.message}`);
  }
  if (result.status !== 0) {
    throw new Error(`keytool failed: ${result.stderr || result.stdout}`);
  }
  return result.stdout;
}

try {
  if (!['create', 'info'].includes(action) || process.argv.length > 3) {
    throw new Error('Usage: pnpm android:signing [create|info]');
  }
  if (action === 'create') {
    if (existsSync(signingDirectory)) {
      throw new Error('Signing directory already exists; use info. Existing signing material is never overwritten.');
    }
    mkdirSync(signingDirectory, { mode: 0o700 });
    writeFileSync(passwordPath, `${randomBytes(32).toString('hex')}\n`, { mode: 0o600, flag: 'wx' });
    runKeytool([
      '-genkeypair',
      '-keystore', keystorePath,
      '-storetype', 'PKCS12',
      '-storepass:file', passwordPath,
      '-keypass:file', passwordPath,
      '-alias', keyAlias,
      '-keyalg', 'RSA',
      '-keysize', '3072',
      '-sigalg', 'SHA256withRSA',
      '-validity', '10000',
      '-dname', 'CN=SnapGet',
      '-noprompt',
    ]);
    chmodSync(keystorePath, 0o600);
  }
  if (!existsSync(keystorePath) || !existsSync(passwordPath)) {
    throw new Error('Local signing material is missing; run pnpm android:signing create to create it.');
  }
  const certificatePem = runKeytool([
    '-exportcert',
    '-rfc',
    '-keystore', keystorePath,
    '-storepass:file', passwordPath,
    '-alias', keyAlias,
  ]);
  const certificate = new X509Certificate(certificatePem);
  if (action === 'create') {
    writeFileSync(certificatePath, certificatePem, { mode: 0o600, flag: 'wx' });
  }
  const manifest = JSON.parse(readFileSync(join(projectDirectory, 'apps/mobile/src/manifest.json'), 'utf8'));
  console.log(`DCloud AppID: ${manifest.appid}`);
  console.log(`Android package: ${manifest['app-plus'].distribute.android.packagename}`);
  console.log(`Key alias: ${keyAlias}`);
  console.log(`SHA1: ${certificate.fingerprint}`);
  console.log(`SHA256: ${certificate.fingerprint256}`);
  console.log(`MD5: ${createHash('md5').update(certificate.raw).digest('hex').match(/../g).join(':').toUpperCase()}`);
  console.log(`Certificate: ${certificatePath}`);
  console.log(`Keystore: ${keystorePath}`);
  console.log(`Password file (not printed): ${passwordPath}`);
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
