package com.gaokao.db.common;

import javax.crypto.Mac;
import javax.crypto.SecretKeyFactory;
import javax.crypto.spec.PBEKeySpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Base64;

/**
 * 账号与令牌工具：
 *   密码用 PBKDF2-HMAC-SHA256 加盐存储（不引第三方库，JDK 自带）；
 *   令牌是自包含的 HMAC-SHA256 签名串，不依赖 Redis，服务重启也不掉登录。
 */
public final class SecurityUtil {

    private static final int ITERATIONS = 120000;
    private static final int KEY_BITS = 256;
    private static final SecureRandom RANDOM = new SecureRandom();
    private static final String SECRET =
            System.getProperty("gaokao.auth.secret", "gaokao-db-auth-secret-2026-local");
    private static final long TOKEN_TTL_SECONDS = 7L * 24 * 3600;

    private SecurityUtil() {
    }

    public static class TokenInfo {
        public long userId;
        public String username;
        public String role;
        public long expireAt;

        public long getUserId() { return userId; }
        public String getUsername() { return username; }
        public String getRole() { return role; }
        public long getExpireAt() { return expireAt; }
    }

    /** 生成形如 pbkdf2$120000$saltBase64$hashBase64 的哈希串 */
    public static String hashPassword(String raw) {
        byte[] salt = new byte[16];
        RANDOM.nextBytes(salt);
        byte[] hash = pbkdf2(raw, salt, ITERATIONS);
        return "pbkdf2$" + ITERATIONS + "$"
                + Base64.getEncoder().encodeToString(salt) + "$"
                + Base64.getEncoder().encodeToString(hash);
    }

    public static boolean verifyPassword(String raw, String stored) {
        if (raw == null || stored == null) {
            return false;
        }
        String[] parts = stored.split("\\$");
        if (parts.length != 4 || !"pbkdf2".equals(parts[0])) {
            return false;
        }
        try {
            int iter = Integer.parseInt(parts[1]);
            byte[] salt = Base64.getDecoder().decode(parts[2]);
            byte[] expect = Base64.getDecoder().decode(parts[3]);
            byte[] actual = pbkdf2(raw, salt, iter);
            return MessageDigest.isEqual(expect, actual);
        } catch (Exception e) {
            return false;
        }
    }

    private static byte[] pbkdf2(String raw, byte[] salt, int iterations) {
        try {
            PBEKeySpec spec = new PBEKeySpec(raw.toCharArray(), salt, iterations, KEY_BITS);
            SecretKeyFactory f = SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256");
            return f.generateSecret(spec).getEncoded();
        } catch (Exception e) {
            throw new IllegalStateException("PBKDF2 不可用", e);
        }
    }

    /** 令牌格式：base64url(uid|role|username|exp).base64url(hmac) */
    public static String createToken(long userId, String username, String role) {
        long exp = System.currentTimeMillis() / 1000 + TOKEN_TTL_SECONDS;
        String payload = userId + "|" + role + "|" + username + "|" + exp;
        String p = Base64.getUrlEncoder().withoutPadding()
                .encodeToString(payload.getBytes(StandardCharsets.UTF_8));
        String sig = sign(p);
        return p + "." + sig;
    }

    public static TokenInfo parseToken(String token) {
        if (token == null || token.trim().isEmpty()) {
            return null;
        }
        String t = token.trim();
        if (t.regionMatches(true, 0, "Bearer ", 0, 7)) {
            t = t.substring(7).trim();
        }
        int dot = t.indexOf('.');
        if (dot <= 0 || dot == t.length() - 1) {
            return null;
        }
        String p = t.substring(0, dot);
        String sig = t.substring(dot + 1);
        if (!MessageDigest.isEqual(sign(p).getBytes(StandardCharsets.UTF_8),
                sig.getBytes(StandardCharsets.UTF_8))) {
            return null;
        }
        try {
            String payload = new String(Base64.getUrlDecoder().decode(p), StandardCharsets.UTF_8);
            String[] a = payload.split("\\|");
            if (a.length != 4) {
                return null;
            }
            long exp = Long.parseLong(a[3]);
            if (exp < System.currentTimeMillis() / 1000) {
                return null;
            }
            TokenInfo info = new TokenInfo();
            info.userId = Long.parseLong(a[0]);
            info.role = a[1];
            info.username = a[2];
            info.expireAt = exp;
            return info;
        } catch (Exception e) {
            return null;
        }
    }

    private static String sign(String payload) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(SECRET.getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            return Base64.getUrlEncoder().withoutPadding()
                    .encodeToString(mac.doFinal(payload.getBytes(StandardCharsets.UTF_8)));
        } catch (Exception e) {
            throw new IllegalStateException("HMAC 计算失败", e);
        }
    }
}
