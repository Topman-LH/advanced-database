package com.gaokao.db.service;

import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;

/**
 * 离线向量化：把文本切成字符 uni-gram / bi-gram，做带符号的特征哈希映射到 128 维，再 L2 归一。
 * 不依赖外部 embedding 服务，离线可复现；语义能力有限，所以检索时再叠一层关键词覆盖率。
 */
@Service
public class EmbeddingService {

    public static final int DIM = 128;
    private static final int FNV_OFFSET = 0x811c9dc5;
    private static final int FNV_PRIME = 0x01000193;

    public double[] embed(String text) {
        double[] v = new double[DIM];
        if (text == null || text.isEmpty()) {
            return v;
        }
        List<Integer> cps = new ArrayList<>();
        String lower = text.toLowerCase();
        for (int i = 0; i < lower.length(); ) {
            int cp = lower.codePointAt(i);
            if (Character.isLetterOrDigit(cp)) {
                cps.add(cp);
            }
            i += Character.charCount(cp);
        }
        for (int i = 0; i < cps.size(); i++) {
            add(v, cps.get(i), 1.0);
            if (i + 1 < cps.size()) {
                int h = fnvPair(cps.get(i), cps.get(i + 1));
                int idx = Math.floorMod(h, DIM);
                double sign = ((h >>> 7) & 1) == 1 ? 1.0 : -1.0;
                v[idx] += sign * 1.5;
            }
        }
        double norm = 0;
        for (double x : v) {
            norm += x * x;
        }
        norm = Math.sqrt(norm);
        if (norm > 0) {
            for (int i = 0; i < DIM; i++) {
                v[i] /= norm;
            }
        }
        return v;
    }

    private void add(double[] v, int cp, double w) {
        int h = fnvSingle(cp);
        int idx = Math.floorMod(h, DIM);
        double sign = ((h >>> 7) & 1) == 1 ? 1.0 : -1.0;
        v[idx] += sign * w;
    }

    private static int fnvSingle(int cp) {
        int h = FNV_OFFSET;
        h ^= (cp & 0xffff);
        h *= FNV_PRIME;
        return h;
    }

    private static int fnvPair(int cp1, int cp2) {
        int h = FNV_OFFSET;
        h ^= (cp1 & 0xffff);
        h *= FNV_PRIME;
        h ^= (cp2 & 0xffff);
        h *= FNV_PRIME;
        return h;
    }

    public double cosine(double[] a, double[] b) {
        if (a == null || b == null || a.length != DIM || b.length != DIM) {
            return 0;
        }
        double s = 0;
        for (int i = 0; i < DIM; i++) {
            s += a[i] * b[i];
        }
        return s;
    }

    public String toJson(double[] v) {
        StringBuilder sb = new StringBuilder("[");
        for (int i = 0; i < v.length; i++) {
            if (i > 0) sb.append(',');
            sb.append(Math.round(v[i] * 10000.0) / 10000.0);
        }
        return sb.append(']').toString();
    }

    public double[] fromJson(String json) {
        double[] v = new double[DIM];
        if (json == null) {
            return v;
        }
        String s = json.trim();
        if (s.startsWith("[")) s = s.substring(1);
        if (s.endsWith("]")) s = s.substring(0, s.length() - 1);
        String[] parts = s.split(",");
        for (int i = 0; i < DIM && i < parts.length; i++) {
            try {
                v[i] = Double.parseDouble(parts[i].trim());
            } catch (NumberFormatException ignore) {
                v[i] = 0;
            }
        }
        return v;
    }
}
