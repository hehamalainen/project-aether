use vstd::prelude::*;
verus! {
pub open spec fn s_retries(a:u8,b:u8,c:u8)->int {
if c > 100 || b == 0 { 0 } else { if ((a as int - ((a as int * c as int + 99) / 100)) / (b as int)) > 3 { 3 } else { (a as int - ((a as int * c as int + 99) / 100)) / (b as int) } }
}
pub fn retries(a: u8, b: u8, c: u8) -> (r: u8)
 ensures r as int == s_retries(a,b,c)
{
proof {
assert((a as int) <= 255);
assert((b as int) <= 255);
assert((c as int) <= 255);
assert((a as int) * (c as int) <= 65025) by(nonlinear_arith);
assert((a as int) * (c as int) + 99 <= 65324) by(nonlinear_arith);
assert((c as int) <= 100 ==> ((a as int) * (c as int) + 99) / 100 <= (a as int)) by(nonlinear_arith);
}
let aa: u32 = a as u32;
let cc: u32 = c as u32;
let reserve: u32 = if c > 100 { 0 } else { (aa * cc + 99) / 100 };
let available: u32 = aa - reserve;
let cost: u32 = b as u32;
let count: u32 = if c > 100 { 0 } else { if b == 0 { 0 } else { available / cost } };
let limited: u32 = if count > 3 { 3 } else { count };
limited as u8
}
}

verus! {
pub open spec fn s_review_blocks(a:u8,b:u8,c:u8)->int {
if c > 100 { a as int } else { ((a as int * c as int + 99) / 100) }
}
pub fn review_blocks(a: u8, b: u8, c: u8) -> (r: u8)
 ensures r as int == s_review_blocks(a,b,c)
{
proof {
assert((a as int) <= 255);
assert((b as int) <= 255);
assert((c as int) <= 255);
assert((a as int) * (c as int) <= 65025) by(nonlinear_arith);
assert((a as int) * (c as int) + 99 <= 65324) by(nonlinear_arith);
assert((c as int) <= 100 ==> ((a as int) * (c as int) + 99) / 100 <= (a as int)) by(nonlinear_arith);
}
let aa: u32 = a as u32;
let cc: u32 = c as u32;
let blocks: u32 = if c > 100 { aa } else { (aa * cc + 99) / 100 };
blocks as u8
}
}

verus! {
pub open spec fn s_capacity(a:u8,b:u8,c:u8)->int {
if c > 100 { 0 } else { (a as int) - ((a as int * c as int + 99) / 100) }
}
pub fn capacity(a: u8, b: u8, c: u8) -> (r: u8)
 ensures r as int == s_capacity(a,b,c)
{
proof {
assert((a as int) <= 255);
assert((b as int) <= 255);
assert((c as int) <= 255);
assert((a as int) * (c as int) <= 65025) by(nonlinear_arith);
assert((a as int) * (c as int) + 99 <= 65324) by(nonlinear_arith);
assert((c as int) <= 100 ==> ((a as int) * (c as int) + 99) / 100 <= (a as int)) by(nonlinear_arith);
}
let aa: u32 = a as u32;
let cc: u32 = c as u32;
let reserve: u32 = if c > 100 { aa } else { (aa * cc + 99) / 100 };
if c > 100 { 0 } else { (aa - reserve) as u8 }
}
}

verus! {
pub open spec fn s_spend(a:u8,b:u8,c:u8)->int {
if (s_retries(a, b, c) * (b as int)) > s_capacity(a, b, c) { s_capacity(a, b, c) } else { s_retries(a, b, c) * (b as int) }
}
pub fn spend(a: u8, b: u8, c: u8) -> (r: u8)
 ensures r as int == s_spend(a,b,c)
{
let attempts: u16 = retries(a, b, c) as u16;
let cost: u16 = b as u16;
let cap: u16 = capacity(a, b, c) as u16;
let charge: u16 = attempts * cost;
if charge > cap { cap as u8 } else { charge as u8 }
}
}

pub mod locked_codex {
use vstd::prelude::*;
verus! {
pub open spec fn s_retries(a:u8,b:u8,c:u8)->int {
if c > 100 || b == 0 { 0 } else { if ((a as int - ((a as int * c as int + 99) / 100)) / (b as int)) > 3 { 3 } else { (a as int - ((a as int * c as int + 99) / 100)) / (b as int) } }
}
pub open spec fn s_review_blocks(a:u8,b:u8,c:u8)->int {
if c > 100 { a as int } else { (a as int * c as int + 99) / 100 }
}
pub open spec fn s_capacity(a:u8,b:u8,c:u8)->int {
if c > 100 { 0 } else { (a as int) - s_review_blocks(a, b, c) }
}
pub open spec fn s_spend(a:u8,b:u8,c:u8)->int {
if s_retries(a, b, c) * (b as int) > s_capacity(a, b, c) { s_capacity(a, b, c) } else { s_retries(a, b, c) * (b as int) }
}
}
}
pub mod locked_gemini {
use vstd::prelude::*;
verus! {
pub open spec fn s_retries(a:u8,b:u8,c:u8)->int {
if c > 100 || b == 0 { 0 } else { if ((a as int - ((a as int * c as int + 99) / 100)) / (b as int)) > 3 { 3 } else { (a as int - ((a as int * c as int + 99) / 100)) / (b as int) } }
}
pub open spec fn s_review_blocks(a:u8,b:u8,c:u8)->int {
if c > 100 { a as int } else { (a as int * c as int + 99) / 100 }
}
pub open spec fn s_capacity(a:u8,b:u8,c:u8)->int {
a as int - s_review_blocks(a, b, c)
}
pub open spec fn s_spend(a:u8,b:u8,c:u8)->int {
if s_retries(a, b, c) * (b as int) > s_capacity(a, b, c) { s_capacity(a, b, c) } else { s_retries(a, b, c) * (b as int) }
}
}
}
verus! {
pub proof fn bind_retries(a:u8,b:u8,c:u8)
 ensures
    s_retries(a,b,c) == locked_codex::s_retries(a,b,c),
    s_retries(a,b,c) == locked_gemini::s_retries(a,b,c),
{}
pub proof fn bind_review_blocks(a:u8,b:u8,c:u8)
 ensures
    s_review_blocks(a,b,c) == locked_codex::s_review_blocks(a,b,c),
    s_review_blocks(a,b,c) == locked_gemini::s_review_blocks(a,b,c),
{}
pub proof fn bind_capacity(a:u8,b:u8,c:u8)
 ensures
    s_capacity(a,b,c) == locked_codex::s_capacity(a,b,c),
    s_capacity(a,b,c) == locked_gemini::s_capacity(a,b,c),
{}
pub proof fn bind_spend(a:u8,b:u8,c:u8)
 ensures
    s_spend(a,b,c) == locked_codex::s_spend(a,b,c),
    s_spend(a,b,c) == locked_gemini::s_spend(a,b,c),
{}
}
