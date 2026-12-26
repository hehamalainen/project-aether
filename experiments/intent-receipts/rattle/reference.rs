//! Rust reference for the comparison. The script supplies the unedited
//! receipt_core.rs from the original Aether promotion as a sibling file.
#[allow(dead_code)]
mod receipt_core;
use receipt_core::*;
use std::io::{self, Read, Write};

struct Cursor<'a>(&'a [u8]);
impl Cursor<'_> {
    fn take(&mut self, n: usize) -> &[u8] {
        let (prefix, rest) = self.0.split_at(n);
        self.0 = rest;
        prefix
    }
    fn byte(&mut self) -> u8 {
        self.take(1)[0]
    }
    fn word(&mut self) -> u64 {
        u64::from_le_bytes(self.take(8).try_into().unwrap())
    }
    fn flag(&mut self) -> bool {
        match self.byte() {
            1 => true,
            0 => false,
            _ => panic!("bad flag"),
        }
    }
    fn id(&mut self) -> Vec<u8> {
        let n = usize::try_from(self.word()).unwrap();
        self.take(n).to_vec()
    }
    fn optional(&mut self) -> Option<Vec<u8>> {
        let present = self.flag();
        let data = self.id();
        present.then_some(data)
    }
    fn ids(&mut self) -> Vec<Vec<u8>> {
        (0..self.word()).map(|_| self.id()).collect()
    }
    fn decision(&mut self, out: &mut Vec<u8>) {
        let target = self.id();
        let status = [
            Status::Ingested,
            Status::Pending,
            Status::Evaluating,
            Status::Promoted,
            Status::Rejected,
            Status::Quarantined,
            Status::Superseded,
        ][self.byte() as usize];
        let rejection =
            [Rejection::Gate, Rejection::Apply, Rejection::Unspecified][self.byte() as usize];
        let signals = Signals {
            rejection,
            conflict: self.flag(),
        };
        let head = self.optional();
        let seq = self.word() as i64;
        let rows: Vec<_> = (0..self.word())
            .map(|i| Promotion {
                id: i.to_string(),
                included: self.ids(),
                excluded: self.ids(),
                to_head_id: self.id(),
                to_head_sequence: self.word() as i64,
            })
            .collect();
        let gate_status = |n: u8| {
            [
                GateStatus::Pending,
                GateStatus::Running,
                GateStatus::Pass,
                GateStatus::Fail,
                GateStatus::Skip,
                GateStatus::Error,
            ][n as usize]
        };
        let gates: Vec<_> = (0..self.word())
            .map(|_| Gate {
                assigned_to: self.optional(),
                in_snapshot: self.flag(),
                status: gate_status(self.byte()),
            })
            .collect();
        let attempts: Vec<_> = (0..self.word())
            .map(|_| Attempt {
                members: self.ids(),
                assigned_to: self.optional(),
                statuses: self.id().into_iter().map(gate_status).collect(),
            })
            .collect();
        let d = build_receipt_from_evidence(
            &rows,
            &gates,
            &attempts,
            &target,
            status,
            signals,
            (head.as_deref(), seq),
        );
        let revision = d.revision.map(|r| {
            let at = rows
                .iter()
                .position(|p| std::ptr::eq(p, r.promotion))
                .unwrap();
            (at as u64 + 1, r.is_current_head)
        });
        assert_eq!(revision.is_some(), d.made_it_in);
        let (index, current) = revision.unwrap_or((0, false));
        out.extend_from_slice(&index.to_le_bytes());
        out.push(current as u8);
        out.push(match d.outcome {
            Outcome::Promoted => 1,
            Outcome::InProgress => 2,
            Outcome::NotPromoted => 3,
        });
        out.push(match d.reason {
            None => 0,
            Some(Reason::AwaitingPromotion) => 1,
            Some(Reason::GateFailed) => 2,
            Some(Reason::ApplyFailed) => 3,
            Some(Reason::SupersededByConflict) => 4,
            Some(Reason::Superseded) => 5,
            Some(Reason::Quarantined) => 6,
            Some(Reason::Rejected) => 7,
            Some(Reason::ExcludedFromPromotion) => 8,
            Some(Reason::MissingPromotionRecord) => 9,
        });
    }
    fn flags(&mut self, out: &mut Vec<u8>) {
        let head = self.optional();
        let seq = self.word() as i64;
        let row = self.id();
        let n = self.word() as i64;
        let recorded = self.flag();
        let (actual, old) = head_flags(head.as_deref(), seq, &row, n, recorded);
        out.extend_from_slice(&[actual as u8, old as u8]);
    }
}

fn main() {
    let mut buffer = Vec::new();
    io::stdin().read_to_end(&mut buffer).unwrap();
    let mut cursor = Cursor(&buffer);
    let mut out = Vec::new();
    while !cursor.0.is_empty() {
        match cursor.byte() {
            1 => cursor.decision(&mut out),
            2 => cursor.flags(&mut out),
            _ => panic!("unknown mode"),
        }
    }
    io::stdout().write_all(&out).unwrap();
}
