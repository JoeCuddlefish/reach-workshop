//! Points and directions: (x, y, z), z being up.

pub type Vec3 = [f64; 3];

pub fn dot(a: Vec3, b: Vec3) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
pub fn cross(a: Vec3, b: Vec3) -> Vec3 {
    [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]
}
pub fn sub(a: Vec3, b: Vec3) -> Vec3 {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
pub fn length(v: Vec3) -> f64 {
    dot(v, v).sqrt()
}
pub fn unit(v: Vec3) -> Vec3 {
    let n = length(v);
    if n > 1e-6 { v.map(|c| c / n) } else { v }
}
