package com.gaokao.db.controller;

import com.gaokao.db.common.AuthContext;
import com.gaokao.db.common.Result;
import com.gaokao.db.common.SecurityUtil;
import com.gaokao.db.service.AuthService;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.servlet.http.HttpServletRequest;
import java.util.Map;

@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;

    @PostMapping("/register")
    public Result<Map<String, Object>> register(@RequestBody Map<String, Object> body) {
        return Result.ok(authService.register(
                str(body.get("username")), str(body.get("password")),
                str(body.get("realName")), str(body.get("phone"))));
    }

    @PostMapping("/login")
    public Result<Map<String, Object>> login(@RequestBody Map<String, Object> body) {
        return Result.ok(authService.login(str(body.get("username")), str(body.get("password"))));
    }

    @GetMapping("/me")
    public Result<Map<String, Object>> me(HttpServletRequest request) {
        SecurityUtil.TokenInfo info = AuthContext.require(request);
        return Result.ok(authService.me(info.userId));
    }

    private String str(Object o) {
        return o == null ? null : String.valueOf(o);
    }
}
