//! Experimental IPC boundary. The adjacent program is installed by the study
//! runner in a private directory. No Rust classifier is used as a fallback.
use crate::receipt_core::{
    Attempt, Decision, Gate, GateStatus, Outcome, Promotion, Reason, Rejection, Revision, Signals,
    Status,
};
use sqlx::Error;
use std::{path::PathBuf, process::Stdio, time::Duration};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    process::Command,
};

fn protocol() -> Error {
    Error::Protocol("invalid Aether Rattle receipt response".into())
}

fn executable() -> Result<PathBuf, Error> {
    let path = std::env::current_exe()?;
    let mut root = path.parent().ok_or_else(protocol)?;
    if root.file_name() == Some(std::ffi::OsStr::new("deps")) {
        root = root.parent().ok_or_else(protocol)?;
    }
    Ok(root.join("receipt-engine"))
}

async fn invoke<const N: usize>(request: Vec<u8>) -> Result<[u8; N], Error> {
    // All command names are fixed at installation. The decoded data goes
    // through stdin only. A timeout, missing program or bad response fails the read.
    let mut child = Command::new(executable()?)
        .env_clear()
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .kill_on_drop(true)
        .spawn()?;
    let action = async {
        let mut input = child.stdin.take().ok_or_else(protocol)?;
        let mut output = child.stdout.take().ok_or_else(protocol)?.take(N as u64 + 1);
        let mut bytes = Vec::with_capacity(N + 1);
        input.write_all(&request).await?;
        drop(input);
        output.read_to_end(&mut bytes).await?;
        if bytes.len() != N || !child.wait().await?.success() {
            return Err(protocol());
        }
        bytes.try_into().map_err(|_| protocol())
    };
    tokio::time::timeout(Duration::from_secs(15), action)
        .await
        .map_err(|_| Error::Protocol("Aether Rattle receipt timed out".into()))?
}

fn count(out: &mut Vec<u8>, n: usize) {
    out.extend_from_slice(&(n as u64).to_le_bytes());
}
fn bytes(out: &mut Vec<u8>, s: &[u8]) {
    count(out, s.len());
    out.extend_from_slice(s);
}
fn optional(out: &mut Vec<u8>, s: Option<&[u8]>) {
    out.push(s.is_some() as u8);
    bytes(out, s.unwrap_or_default());
}
fn ids(out: &mut Vec<u8>, values: &[Vec<u8>]) {
    count(out, values.len());
    for id in values {
        bytes(out, id);
    }
}
fn state(status: GateStatus) -> u8 {
    match status {
        GateStatus::Pending => 0,
        GateStatus::Running => 1,
        GateStatus::Pass => 2,
        GateStatus::Fail => 3,
        GateStatus::Skip => 4,
        GateStatus::Error => 5,
    }
}
fn decode_flag(v: u8) -> Result<bool, Error> {
    match v {
        0 => Ok(false),
        1 => Ok(true),
        _ => Err(protocol()),
    }
}

pub(crate) async fn head_flags(
    id: Option<&[u8]>,
    sequence: i64,
    row: &[u8],
    n: i64,
    recorded: bool,
) -> Result<(bool, bool), Error> {
    let mut buf = vec![2];
    optional(&mut buf, id);
    buf.extend_from_slice(&sequence.to_le_bytes());
    bytes(&mut buf, row);
    buf.extend_from_slice(&n.to_le_bytes());
    buf.push(recorded as u8);
    let [a, b] = invoke(buf).await?;
    if decode_flag(b)? != recorded {
        return Err(protocol());
    }
    Ok((decode_flag(a)?, recorded))
}

fn decode(data: [u8; 11], rows: &[Promotion]) -> Result<Decision<'_>, Error> {
    let ordinal = usize::try_from(u64::from_le_bytes(
        data[..8].try_into().map_err(|_| protocol())?,
    ))
    .map_err(|_| protocol())?;
    let current = decode_flag(data[8])?;
    if ordinal != 0 {
        if data[9] != 1 || data[10] != 0 {
            return Err(protocol());
        }
        let row = rows.get(ordinal - 1).ok_or_else(protocol)?;
        return Ok(Decision {
            made_it_in: true,
            outcome: Outcome::Promoted,
            revision: Some(Revision {
                promotion: row,
                is_current_head: current,
            }),
            reason: None,
        });
    }
    if current {
        return Err(protocol());
    }
    let outcome = match data[9] {
        2 => Outcome::InProgress,
        3 => Outcome::NotPromoted,
        _ => return Err(protocol()),
    };
    let reason = match data[10] {
        1 => Reason::AwaitingPromotion,
        2 => Reason::GateFailed,
        3 => Reason::ApplyFailed,
        4 => Reason::SupersededByConflict,
        5 => Reason::Superseded,
        6 => Reason::Quarantined,
        7 => Reason::Rejected,
        8 => Reason::ExcludedFromPromotion,
        9 => Reason::MissingPromotionRecord,
        _ => return Err(protocol()),
    };
    Ok(Decision {
        made_it_in: false,
        outcome,
        revision: None,
        reason: Some(reason),
    })
}

pub(crate) async fn receipt<'a>(
    rows: &'a [Promotion],
    gates: &[Gate],
    attempts: &[Attempt],
    target: &[u8],
    status: Status,
    signals: Signals,
    head: (Option<&[u8]>, i64),
) -> Result<Decision<'a>, Error> {
    let mut buf = vec![1];
    bytes(&mut buf, target);
    buf.push(match status {
        Status::Ingested => 0,
        Status::Pending => 1,
        Status::Evaluating => 2,
        Status::Promoted => 3,
        Status::Rejected => 4,
        Status::Quarantined => 5,
        Status::Superseded => 6,
    });
    buf.push(match signals.rejection {
        Rejection::Gate => 0,
        Rejection::Apply => 1,
        Rejection::Unspecified => 2,
    });
    buf.push(signals.conflict as u8);
    optional(&mut buf, head.0);
    buf.extend_from_slice(&head.1.to_le_bytes());
    count(&mut buf, rows.len());
    for p in rows {
        ids(&mut buf, &p.included);
        ids(&mut buf, &p.excluded);
        bytes(&mut buf, &p.to_head_id);
        buf.extend_from_slice(&p.to_head_sequence.to_le_bytes());
    }
    count(&mut buf, gates.len());
    for g in gates {
        optional(&mut buf, g.assigned_to.as_deref());
        buf.push(g.in_snapshot as u8);
        buf.push(state(g.status));
    }
    count(&mut buf, attempts.len());
    for a in attempts {
        ids(&mut buf, &a.members);
        optional(&mut buf, a.assigned_to.as_deref());
        count(&mut buf, a.statuses.len());
        buf.extend(a.statuses.iter().copied().map(state));
    }
    decode(invoke(buf).await?, rows)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rejects_invalid_receipt_frames() {
        for data in [
            [0; 11],
            [0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 1],
            [0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0],
            [0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 10],
            [1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0],
            [1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2],
            [0, 0, 0, 0, 0, 0, 0, 0, 2, 2, 1],
        ] {
            assert!(decode(data, &[]).is_err());
        }
        assert!(decode([0, 0, 0, 0, 0, 0, 0, 0, 0, 2, 1], &[]).is_ok());
    }
}
