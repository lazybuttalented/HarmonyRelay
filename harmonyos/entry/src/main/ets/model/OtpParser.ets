/**
 * Local verification code (OTP) filter on HarmonyOS side.
 * Ensures ordinary text/messages remain on the phone and only genuine OTP codes are forwarded.
 */

export interface ParsedOtp {
  code: string;
  sender: string;
  rawText: string;
}

const OTP_KEYWORDS: string[] = [
  '验证码', '校验码', '动态码', '动态密码', '确认码', '安全码', '登录码', '口令',
  'verification code', 'verify code', 'passcode', 'security code', 'otp', 'auth code'
];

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
  const hasKeyword = OTP_KEYWORDS.some((kw) => lower.includes(kw));
  if (!hasKeyword) {
    return null;
  }

  // Strip URLs and 11-digit Chinese mobile numbers
  const sanitized = cleaned
    .replace(/https?:\/\/\S+/gi, ' ')
    .replace(/(^|\D)1[3-9]\d{9}(\D|$)/g, ' ');

  const patterns: RegExp[] = [
    /(?:验证码|校验码|动态码|动态密码|确认码|安全码|登录码|口令)[^0-9A-Za-z\n]{0,12}([0-9]{4,8})(?![0-9])/i,
    /(?:verification\s*code|verify\s*code|passcode|security\s*code|otp)[^0-9A-Za-z\n]{0,12}([0-9]{4,8})(?![0-9])/i,
    /(?<![0-9])([0-9]{4,8})(?![0-9])/
  ];

  const signMatch = cleaned.match(/【([^【】]{1,24})】|\[([^\[\]]{1,24})\]/);
  const sender = signMatch ? (signMatch[1] || signMatch[2] || '短信验证码') : '短信验证码';

  for (const reg of patterns) {
    const m = sanitized.match(reg);
    if (m && m[1]) {
      return { code: m[1], sender, rawText: cleaned };
    }
  }
  return null;
}
