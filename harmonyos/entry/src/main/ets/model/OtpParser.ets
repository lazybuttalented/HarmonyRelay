/**
 * Local verification code (OTP) filter on HarmonyOS side.
 * Strictly mirrored 1:1 with windows/app/otp_parser.py and verified against tests/otp_cases.json.
 * Only extracts digits syntactically bound to a verification-code cue (no loose arbitrary-number fallback).
 */

export interface ParsedOtp {
  code: string;
  sender: string;
  rawText: string;
}

const OTP_KEYWORDS: string[] = [
  '验证码', '校验码', '动态码', '动态密码', '确认码', '安全码', '登录码', '口令', '短信码', '一次性密码',
  'verification code', 'verify code', 'passcode', 'security code', 'one-time password', 'auth code', 'login code', 'otp'
];

const NON_OTP_PREFIX: RegExp =
  /(?:订单号|订单|单号|编号|流水号|运单号|快递单号|尾号|手机号|手机|电话|客服|热线|金额|消费|支出|收入|余额|第|满|减|￥|\$)\s*[:：#]?\s*$/;

const NON_OTP_SUFFIX: RegExp =
  /^\s*(?:元|块|人民币|美元|USD|RMB|年|月|日|号|时|分|秒|%|折|GB|MB|KB|条|次|分钟|小时|期|份|件)/;

const SIGN_BRACKET: RegExp = /【([^【】]{1,24})】|\[([^\[\]]{1,24})\]/;
const BANNER_SENDER: RegExp = /^\s*([^\s|,，:：]{1,18})\s*\|\s*(?:验证码|短信|通知)/;

const PATTERNS: RegExp[] = [
  /(?:验证码|校验码|动态码|动态密码|确认码|安全码|登录码|短信码|一次性密码|口令)[\s:：为是()（）\[\]【】「」《》"“”'\-—]{0,8}([0-9]{4,8})(?![0-9])/gi,
  /(?<![0-9])([0-9]{4,8})[\s（(\[【]{0,3}(?:(?:是您的|为您|为本次|是本次|用于)[^\s,，。！!？?；;0-9\n]{0,8}|(?:登录|注册|验证|校验|动态|安全|短信|本次|手机)?)(?:验证码|校验码|动态码|安全码|确认码)/gi,
  /(?:verification\s*code|verify\s*code|security\s*code|passcode|auth\s*code|login\s*code|one-time\s*password|otp)(?:\s*(?:is|:|-|#|–|—)\s*|\s+)([0-9]{4,8})(?![0-9])/gi,
  /(?<![0-9])([0-9]{4,8})\s+is\s+your\s+(?:[A-Za-z0-9_-]+\s+){0,2}(?:verification|verify|security|login|one-time)\s*(?:code|password)/gi,
  /复制(?:验证码)?\s*[:：]?\s*([0-9]{4,8})(?![0-9])/g
];

export function extractSender(text: string): string {
  const signMatch = text.match(SIGN_BRACKET);
  if (signMatch) {
    return (signMatch[1] || signMatch[2] || '').trim() || '短信验证码';
  }
  const bannerMatch = text.match(BANNER_SENDER);
  if (bannerMatch && bannerMatch[1]) {
    return bannerMatch[1].trim();
  }
  return '短信验证码';
}

export function extractOtp(text: string, allowBareCode: boolean = true): ParsedOtp | null {
  const cleaned = text.trim();
  if (!cleaned) {
    return null;
  }

  // System "Copy verification code" puts a pure 4-8 digit code in the clipboard
  if (allowBareCode && /^[0-9]{4,8}$/.test(cleaned)) {
    return {
      code: cleaned,
      sender: '鸿蒙复制码',
      rawText: cleaned
    };
  }

  const lower = cleaned.toLowerCase();
  const hasKeyword = OTP_KEYWORDS.some((kw) => lower.includes(kw)) || (cleaned.includes('复制') && cleaned.includes('验证'));
  if (!hasKeyword) {
    return null;
  }

  // Strip URLs and 11-digit Chinese mobile numbers
  const sanitized = cleaned
    .replace(/https?:\/\/\S+/gi, ' ')
    .replace(/(?<!\d)1[3-9]\d{9}(?!\d)/g, ' ');

  const sender = extractSender(cleaned);

  for (const baseReg of PATTERNS) {
    const reg = new RegExp(baseReg.source, baseReg.flags);
    let m: RegExpExecArray | null = reg.exec(sanitized);
    while (m !== null) {
      const code = m[1];
      if (code) {
        const groupOffset = m[0].indexOf(code);
        const start = m.index + (groupOffset >= 0 ? groupOffset : 0);
        const end = start + code.length;
        const before = sanitized.substring(Math.max(0, start - 12), start);
        const after = sanitized.substring(end, end + 8);
        const isYear =
          code.length === 4 &&
          (code.startsWith('19') || code.startsWith('20')) &&
          (after.startsWith('年') || after.startsWith('-') || after.startsWith('/'));

        if (!NON_OTP_PREFIX.test(before) && !NON_OTP_SUFFIX.test(after) && !isYear) {
          return { code, sender, rawText: cleaned };
        }
      }
      m = reg.exec(sanitized);
    }
  }
  return null;
}
