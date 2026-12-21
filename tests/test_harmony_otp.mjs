// Cross-platform parity test: runs harmonyos/entry/src/main/ets/model/OtpParser.ets
// against the shared tests/otp_cases.json fixture.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '..');
const etsPath = path.join(repoRoot, 'harmonyos/entry/src/main/ets/model/OtpParser.ets');
const fixturePath = path.join(__dirname, 'otp_cases.json');

const tsSrc = fs.readFileSync(etsPath, 'utf8').replace(/\r\n/g, '\n');
const jsSrc =
  tsSrc
    .replace(/export interface[\s\S]*?\n\}\n/, '')
    .replace(/export function extractSender\(text: string\): string/g, 'function extractSender(text)')
    .replace(
      /export function extractOtp\(text: string, allowBareCode: boolean = true\): ParsedOtp \| null/g,
      'function extractOtp(text, allowBareCode = true)'
    )
    .replace(
      /const (OTP_KEYWORDS|NON_OTP_PREFIX|NON_OTP_SUFFIX|SIGN_BRACKET|BANNER_SENDER|PATTERNS)\s*:\s*[^=]+=/g,
      'const $1 ='
    )
    .replace(/let m:\s*RegExpExecArray \| null\s*=/g, 'let m =') +
  '\nreturn { extractOtp, extractSender };\n';

const { extractOtp } = new Function(jsSrc)();
const { cases } = JSON.parse(fs.readFileSync(fixturePath, 'utf8'));

for (const c of cases) {
  const res = extractOtp(c.text, c.allow_bare_code);
  if (c.expected_code === null) {
    if (res !== null) {
      throw new Error(`Case ${c.name} expected null, got ${JSON.stringify(res)}`);
    }
  } else {
    if (!res || res.code !== c.expected_code || res.sender !== c.expected_sender) {
      throw new Error(
        `Case ${c.name} mismatch: expected (${c.expected_code}, ${c.expected_sender}), got ${JSON.stringify(res)}`
      );
    }
  }
}

console.log(`HARMONYOS_OTP_PARITY_OK (${cases.length} shared cases)`);
