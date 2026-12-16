export function formatINR(value) {
  const num = Number(value || 0);
  return `\u20B9${num.toLocaleString("en-IN", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  })}`;
}

export function simulatePolicyTotals(audit, overrides) {
  if (!audit) return null;

  const billedTotal = Number(audit.summary?.billed_total || 0);
  const disputableTotal = Number(audit.summary?.disputable_with_hospital || 0);
  const roomCap = Number(overrides.roomRentCap || 0);
  const copayPct = Math.max(0, Math.min(100, Number(overrides.copayPercent || 0)));
  const hasRider = Boolean(overrides.hasConsumablesRider);

  // Recompute IRDAI List I non-payable out-of-pocket based on simulated rider state
  const listOneFromFlags = (audit.flags || [])
    .filter((f) => f.irdai_list === "List I" && !f.disputable_with_hospital)
    .map((f) => ({
      amount: Number(f.amount || 0),
      coverable: Boolean(f.covered_by_consumables_rider),
    }));

  const listOneFromRider = (audit.rider_covered_items || []).map((item) => ({
    amount: Number(item.amount || 0),
    coverable: true,
  }));

  const allListOne = [...listOneFromFlags, ...listOneFromRider];
  let nonPayableOop = 0;
  let riderSavedAmount = 0;

  for (const item of allListOne) {
    if (hasRider && item.coverable) {
      riderSavedAmount += item.amount;
    } else {
      nonPayableOop += item.amount;
    }
  }

  // Recompute Indian proportionate room-rent deduction
  const lineItems = audit.line_items || [];
  const roomItems = lineItems.filter(
    (item) => String(item.category || "").toLowerCase() === "room"
  );

  let roomBreached = false;
  let roomExcess = 0;
  let proportionateRatio = 0;
  let proportionateCut = 0;
  let roomImpact = 0;

  if (roomCap > 0 && roomItems.length > 0) {
    const highestRoom = roomItems.reduce((max, cur) =>
      Number(cur.unit_price || 0) > Number(max.unit_price || 0) ? cur : max
    );
    const billedRate = Number(highestRoom.unit_price || 0);
    const days = Number(highestRoom.quantity || 1);

    if (billedRate > roomCap) {
      roomBreached = true;
      proportionateRatio = 1 - roomCap / billedRate;
      roomExcess = Math.round((billedRate - roomCap) * days * 100) / 100;

      const associatedSet = new Set(["surgeon", "doctor", "ot", "procedure"]);
      const associatedSum = lineItems
        .filter((item) => associatedSet.has(String(item.category || "").toLowerCase()))
        .reduce((sum, item) => sum + Number(item.total_price || 0), 0);

      proportionateCut = Math.round(associatedSum * proportionateRatio * 100) / 100;
      roomImpact = Math.round((roomExcess + proportionateCut) * 100) / 100;
    }
  }

  const admissibleBeforeCopay = Math.max(
    0,
    Math.round((billedTotal - disputableTotal - nonPayableOop - roomImpact) * 100) / 100
  );
  const copayAmount = Math.round(admissibleBeforeCopay * (copayPct / 100) * 100) / 100;
  const insurerPayout = Math.round((admissibleBeforeCopay - copayAmount) * 100) / 100;
  const outOfPocket = Math.round((nonPayableOop + roomImpact + copayAmount) * 100) / 100;

  const baselineOop = Number(audit.summary?.estimated_out_of_pocket || 0);
  const oopDelta = Math.round((baselineOop - outOfPocket) * 100) / 100;

  return {
    billedTotal,
    disputableTotal,
    nonPayableOop,
    riderSavedAmount,
    roomBreached,
    roomExcess,
    proportionateRatio,
    proportionateCut,
    roomImpact,
    copayAmount,
    insurerPayout,
    outOfPocket,
    oopDelta,
  };
}
