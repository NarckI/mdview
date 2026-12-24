package io.github.narcki.mdview;

import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.Charset;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * Text files keep their encoding when they are saved, by the same rules as the desktop app: a byte order mark, else
 * strict UTF-8, else Windows-1252, else Latin-1 (which gives every byte back). No Android classes: test/textformat.test.js.
 */
final class TextFormat {
    static final String BOM_UTF8 = "UTF-8-BOM";

    final String text, encoding;

    private TextFormat(String text, String encoding) {
        this.text = text;
        this.encoding = encoding;
    }

    static TextFormat decode(byte[] bytes) {
        int a = bytes.length > 0 ? bytes[0] & 255 : -1, b = bytes.length > 1 ? bytes[1] & 255 : -1;
        String[] names = a == 0xEF && b == 0xBB && bytes.length > 2 && (bytes[2] & 255) == 0xBF ? new String[] {BOM_UTF8}
            : a == 0xFF && b == 0xFE ? new String[] {"UTF-16LE"}
            : a == 0xFE && b == 0xFF ? new String[] {"UTF-16BE"}
            : new String[] {"UTF-8", "windows-1252"};
        for (String name : names) {
            int skip = name.equals(BOM_UTF8) ? 3 : name.startsWith("UTF-16") ? 2 : 0;
            try {
                // A new decoder reports bytes that don't fit instead of replacing them.
                return new TextFormat(charset(name).newDecoder()
                    .decode(ByteBuffer.wrap(bytes, skip, bytes.length - skip)).toString(), name);
            } catch (CharacterCodingException ignored) { }
        }
        return new TextFormat(new String(bytes, StandardCharsets.ISO_8859_1), "ISO-8859-1");
    }

    /** Throws if the encoding has no place for one of the characters. */
    static byte[] encode(String text, String encoding) throws CharacterCodingException {
        if (encoding == null || encoding.isEmpty() || encoding.equals("UTF-8")) return text.getBytes(StandardCharsets.UTF_8);
        if (encoding.equals(BOM_UTF8) || encoding.startsWith("UTF-16")) text = "\uFEFF" + text;
        ByteBuffer out = charset(encoding).newEncoder().encode(CharBuffer.wrap(text));
        return Arrays.copyOf(out.array(), out.limit());
    }

    private static Charset charset(String name) {
        return name.equals(BOM_UTF8) ? StandardCharsets.UTF_8 : Charset.forName(name);
    }
}
