//! JSON with comments: // and /* */ comments and trailing commas, as VS Code's "JSON with Comments" allows.
use crate::util::{Error, Result};
use serde_json::Value;

/// Blanks out comments and trailing commas and keeps every line and column, so an error's position still matches the file.
pub fn strip(text: &str) -> String {
    let mut out: Vec<char> = text.chars().collect();
    let (mut i, n, mut comma) = (0, out.len(), None); // comma: where one is that may turn out to be trailing
    while i < n {
        match out[i] {
            '"' => {
                comma = None;
                i += 1;
                while i < n && out[i] != '"' {
                    i += if out[i] == '\\' { 2 } else { 1 };
                }
                i += 1;
            }
            '/' if i + 1 < n && out[i + 1] == '/' => {
                while i < n && out[i] != '\n' {
                    out[i] = ' ';
                    i += 1;
                }
            }
            '/' if i + 1 < n && out[i + 1] == '*' => {
                let end = (i + 2..n.saturating_sub(1)).find(|&j| out[j] == '*' && out[j + 1] == '/').map_or(n, |j| j + 2);
                for c in &mut out[i..end] {
                    if !matches!(c, '\r' | '\n') {
                        *c = ' ';
                    }
                }
                i = end;
            }
            ',' => {
                comma = Some(i);
                i += 1;
            }
            c => {
                if matches!(c, '}' | ']') {
                    if let Some(at) = comma {
                        out[at] = ' ';
                    }
                }
                if !c.is_whitespace() {
                    comma = None;
                }
                i += 1;
            }
        }
    }
    out.into_iter().collect()
}

pub fn loads(text: &str) -> Result<Value> {
    serde_json::from_str(&strip(text)).map_err(Error::from)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn comments_and_commas() {
        let text = "{\n  // \"no\": 1,\n  \"a\": \"// not, a comment /* \\\" \", /* x\n , */ \"b\": [1, 2,\t],\n}";
        assert_eq!(loads(text).unwrap(), json!({"a": "// not, a comment /* \" ", "b": [1, 2]}));
        assert_eq!(strip(text).lines().count(), text.lines().count());
        assert!(loads("{\"a\": 1 /* never closed").is_err());
        assert!(loads("[1,,]").is_err());
    }
}
