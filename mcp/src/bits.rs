//! Reading, writing and finding data that isn't lined up on whole bytes.
use memchr::memmem::{self, Finder};

#[derive(Debug)]
pub struct EndsEarly;

pub struct Reader<'a> {
    data: &'a [u8],
    pub pos: usize,
}
impl<'a> Reader<'a> {
    pub fn new(data: &'a [u8]) -> Self {
        Reader { data, pos: 0 }
    }
    /// The next n bits, up to 32 of them.
    pub fn bits(&mut self, n: usize) -> Result<u32, EndsEarly> {
        let end = self.pos + n;
        if end > self.data.len() * 8 {
            return Err(EndsEarly);
        }
        if n == 0 {
            return Ok(0);
        }
        let chunk = self.data[self.pos / 8..end.div_ceil(8)].iter().fold(0u64, |v, &b| v << 8 | b as u64);
        self.pos = end;
        Ok((chunk >> (end.wrapping_neg() & 7) & ((1 << n) - 1)) as u32)
    }
    pub fn flag(&mut self) -> Result<bool, EndsEarly> {
        Ok(self.bits(1)? == 1)
    }
    /// A value with a bit in front that says there is none.
    pub fn optional(&mut self, n: usize) -> Result<Option<u32>, EndsEarly> {
        if self.flag()? { Ok(None) } else { self.bits(n).map(Some) }
    }
    pub fn skip(&mut self, n: usize) -> Result<(), EndsEarly> {
        self.pos += n;
        if self.pos > self.data.len() * 8 { Err(EndsEarly) } else { Ok(()) }
    }
    /// Text of up to `limit` characters, ended by a zero if it's shorter.
    pub fn text(&mut self, limit: usize, width: usize) -> Result<String, EndsEarly> {
        let mut units = Vec::new();
        while units.len() < limit {
            match self.bits(width)? {
                0 => break,
                u => units.push(u as u16),
            }
        }
        Ok(String::from_utf16_lossy(&units))
    }
}

#[derive(Default)]
pub struct Writer {
    pub data: Vec<u8>,
    pub size: usize,
}
impl Writer {
    /// Writes the last n bits of a value, up to 32 of them.
    pub fn bits(&mut self, n: usize, value: u32) {
        debug_assert!(n == 32 || value < 1 << n, "{value} doesn't fit in {n} bits");
        let (mut left, value) = (n, value as u64);
        while left > 0 {
            if self.size.is_multiple_of(8) {
                self.data.push(0);
            }
            let room = 8 - self.size % 8;
            let take = room.min(left);
            let part = (value >> (left - take)) & ((1 << take) - 1);
            *self.data.last_mut().unwrap() |= (part << (room - take)) as u8;
            self.size += take;
            left -= take;
        }
    }
    pub fn flag(&mut self, on: bool) {
        self.bits(1, on as u32);
    }
    pub fn optional(&mut self, n: usize, value: Option<u32>) {
        self.flag(value.is_none());
        if let Some(v) = value {
            self.bits(n, v);
        }
    }
    pub fn bytes(&mut self, data: &[u8]) {
        data.iter().for_each(|&b| self.bits(8, b as u32));
    }
    pub fn zeros(&mut self, mut n: usize) {
        while n > 0 {
            let part = n.min(32);
            self.bits(part, 0);
            n -= part;
        }
    }
    /// Copies the bits from `start` up to `end`, as they are.
    pub fn copy(&mut self, data: &[u8], start: usize, end: usize) {
        let mut r = Reader { data, pos: start };
        while r.pos < end {
            let n = (end - r.pos).min(32);
            let v = r.bits(n).expect("it was read before");
            self.bits(n, v);
        }
    }
}

/// Where whole bytes are found in data at any bit, in order for each of the 8 ways they can be out of line.
pub fn find<'a>(data: &'a [u8], wanted: &'a [u8]) -> impl Iterator<Item = usize> + 'a {
    let finder = Finder::new(wanted);
    (0..8).flat_map(move |shift| {
        let moved: Vec<u8> = if shift == 0 { data.to_vec() } else { data.iter().zip(data.iter().skip(1)).map(|(a, b)| a << shift | b >> (8 - shift)).collect() };
        let (mut out, mut from) = (Vec::new(), 0);
        while let Some(i) = finder.find(&moved[from..]) {
            out.push((from + i) * 8 + shift);
            from += i + 1;
        }
        out
    })
}

/// Where bytes are found in data, from a place on.
pub fn find_bytes(data: &[u8], wanted: &[u8], from: usize) -> Option<usize> {
    memmem::find(data.get(from..)?, wanted).map(|i| i + from)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_goes_in_comes_out() {
        let mut w = Writer::default();
        for (n, v) in [(3, 5), (32, 0xDEADBEEF), (1, 0), (13, 4096), (8, 255)] {
            w.bits(n, v);
        }
        w.optional(5, None);
        w.optional(5, Some(17));
        let mut copy = Writer::default();
        copy.bits(2, 1);
        copy.copy(&w.data, 0, w.size);
        assert_eq!(copy.size, w.size + 2);
        for (data, start) in [(&w.data, 0), (&copy.data, 2)] {
            let mut r = Reader { data, pos: start };
            assert_eq!([3, 32, 1, 13, 8].map(|n| r.bits(n).unwrap()), [5, 0xDEADBEEF, 0, 4096, 255]);
            assert_eq!((r.optional(5).unwrap(), r.optional(5).unwrap()), (None, Some(17)));
        }
        assert!(Reader::new(&[1, 2]).bits(17).is_err());
    }

    #[test]
    fn finding() {
        for shift in 0..9 {
            let mut w = Writer::default();
            w.zeros(shift);
            w.bytes(b"\0A\0B\0\0");
            w.zeros(24 - shift);
            assert_eq!(find(&w.data, b"\0A\0B\0\0").collect::<Vec<_>>(), [shift]);
        }
        assert_eq!(find(b"aXbXc", b"X").take_while(|at| at % 8 == 0).count(), 2);
        assert_eq!(find_bytes(b"abcabc", b"bc", 2), Some(4));
        assert_eq!(find_bytes(b"abc", b"bc", 9), None);
    }
}
