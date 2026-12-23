package com.gaokao.db.common;

import javax.servlet.http.HttpServletRequest;

/** 从请求头取当前登录人，取不到或角色不够就抛 BizException */
public final class AuthContext {

    private AuthContext() {
    }

    /** 已登录返回 TokenInfo，未登录返回 null */
    public static SecurityUtil.TokenInfo optional(HttpServletRequest request) {
        if (request == null) {
            return null;
        }
        return SecurityUtil.parseToken(request.getHeader("Authorization"));
    }

    /** 要求已登录，否则 401 */
    public static SecurityUtil.TokenInfo require(HttpServletRequest request) {
        SecurityUtil.TokenInfo info = optional(request);
        if (info == null) {
            throw new BizException(401, "请先登录");
        }
        return info;
    }

    /** 要求指定角色之一，否则 403 */
    public static SecurityUtil.TokenInfo requireRole(HttpServletRequest request, String... roles) {
        SecurityUtil.TokenInfo info = require(request);
        if (roles != null) {
            for (String r : roles) {
                if (r.equalsIgnoreCase(info.role)) {
                    return info;
                }
            }
        }
        throw new BizException(403, "当前账号没有权限执行该操作");
    }
}
