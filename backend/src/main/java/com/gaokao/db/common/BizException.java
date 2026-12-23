package com.gaokao.db.common;

/** 业务异常：带 HTTP 风格的业务码，由全局异常处理器转成 Result.fail */
public class BizException extends RuntimeException {

    private final int code;

    public BizException(int code, String message) {
        super(message);
        this.code = code;
    }

    public int getCode() {
        return code;
    }
}
