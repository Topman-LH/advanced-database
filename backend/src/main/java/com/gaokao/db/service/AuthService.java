package com.gaokao.db.service;

import com.gaokao.db.common.BizException;
import com.gaokao.db.common.SecurityUtil;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Service;

import java.sql.PreparedStatement;
import java.sql.Statement;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

/** 注册、登录与当前用户信息 */
@Service
@RequiredArgsConstructor
public class AuthService {

    private final JdbcTemplate jdbcTemplate;

    private static final Pattern USERNAME = Pattern.compile("^[A-Za-z0-9_]{3,32}$");
    private static final Pattern PHONE = Pattern.compile("^[0-9+\\-]{6,20}$");

    public Map<String, Object> register(String username, String password, String realName, String phone) {
        String u = username == null ? "" : username.trim();
        if (!USERNAME.matcher(u).matches()) {
            throw new BizException(400, "账号需为 3–32 位字母、数字或下划线");
        }
        if (password == null || password.length() < 6 || password.length() > 64) {
            throw new BizException(400, "密码长度需在 6–64 位之间");
        }
        String ph = phone == null ? null : phone.trim();
        if (ph != null && ph.isEmpty()) {
            ph = null;
        }
        if (ph != null && !PHONE.matcher(ph).matches()) {
            throw new BizException(400, "手机号格式不正确");
        }
        Integer dup = jdbcTemplate.queryForObject(
                "SELECT COUNT(*) FROM sys_user WHERE username = ?", Integer.class, u);
        if (dup != null && dup > 0) {
            throw new BizException(409, "该账号已被注册");
        }
        if (ph != null) {
            Integer dp = jdbcTemplate.queryForObject(
                    "SELECT COUNT(*) FROM sys_user WHERE phone = ?", Integer.class, ph);
            if (dp != null && dp > 0) {
                throw new BizException(409, "该手机号已被使用");
            }
        }
        final String phoneVal = ph;
        final String hash = SecurityUtil.hashPassword(password);
        final String name = realName == null || realName.trim().isEmpty() ? null : realName.trim();
        KeyHolder kh = new GeneratedKeyHolder();
        jdbcTemplate.update(con -> {
            PreparedStatement ps = con.prepareStatement(
                    "INSERT INTO sys_user (username, password_hash, real_name, phone, role, status) "
                            + "VALUES (?, ?, ?, ?, 'STUDENT', 1)", Statement.RETURN_GENERATED_KEYS);
            ps.setString(1, u);
            ps.setString(2, hash);
            ps.setString(3, name);
            ps.setString(4, phoneVal);
            return ps;
        }, kh);
        long id = kh.getKey() == null ? 0 : kh.getKey().longValue();
        return issue(id, u, "STUDENT", name);
    }

    public Map<String, Object> login(String username, String password) {
        String u = username == null ? "" : username.trim();
        if (u.isEmpty() || password == null || password.isEmpty()) {
            throw new BizException(400, "账号和密码不能为空");
        }
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT id, username, password_hash AS passwordHash, real_name AS realName, "
                        + "phone, role, status FROM sys_user WHERE username = ?", u);
        if (rows.isEmpty()) {
            throw new BizException(401, "账号或密码不正确");
        }
        Map<String, Object> row = rows.get(0);
        int status = ((Number) row.get("status")).intValue();
        if (status != 1) {
            throw new BizException(403, "账号已被禁用，请联系管理员");
        }
        String stored = (String) row.get("passwordHash");
        if (!SecurityUtil.verifyPassword(password, stored)) {
            throw new BizException(401, "账号或密码不正确");
        }
        long id = ((Number) row.get("id")).longValue();
        jdbcTemplate.update("UPDATE sys_user SET last_login_at = NOW() WHERE id = ?", id);
        return issue(id, (String) row.get("username"), (String) row.get("role"),
                (String) row.get("realName"));
    }

    public Map<String, Object> me(long userId) {
        List<Map<String, Object>> rows = jdbcTemplate.queryForList(
                "SELECT id, username, real_name AS realName, phone, role, status, "
                        + "last_login_at AS lastLoginAt, create_time AS createTime "
                        + "FROM sys_user WHERE id = ?", userId);
        if (rows.isEmpty()) {
            throw new BizException(401, "账号不存在");
        }
        return rows.get(0);
    }

    private Map<String, Object> issue(long id, String username, String role, String realName) {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("userId", id);
        out.put("username", username);
        out.put("realName", realName);
        out.put("role", role);
        out.put("token", SecurityUtil.createToken(id, username, role));
        return out;
    }

    /** 管理员查看账号列表（不返回密码哈希） */
    public List<Map<String, Object>> listUsers() {
        return jdbcTemplate.queryForList(
                "SELECT id, username, real_name AS realName, phone, role, status, "
                        + "last_login_at AS lastLoginAt, create_time AS createTime "
                        + "FROM sys_user ORDER BY id");
    }
}
