#include "cpu/ppc_ops.h"
#include "kernel/exports.h"

// TU1 reads the XAM device pointer through 0x820009AC at 0x822FE520.
// The slot must exist even when no XAM device has been created.
KERNEL_DATA(0x1BF, VdGlobalXamDevice, 4);

// Use the buffer sizes returned at the stack addresses passed in r8.
void BodycountSaveListSize(PPCContext& ctx, uint8_t* base) {
    ctx.r[5] = PPC_LD32(ctx.r[1] + 88);  // 8241D8C8
}

void BodycountSaveLookupSize(PPCContext& ctx, uint8_t* base) {
    ctx.r[5] = PPC_LD32(ctx.r[1] + 292);  // 824398F8
}

void BodycountSavedAmmo(PPCContext& ctx, uint8_t* base) {
    // 82D28330 saves a raw LEVEL pointer. The GUI heap precedes LEVEL and
    // grew from 0, 512, 768 or 896 KiB extra to 1 MiB. Match the exact offset
    // of the live descriptor without dereferencing the old pointer.
    const auto live = uint32_t(ctx.r[9]);
    if (live < 0x47DE0000 || live >= 0x47E00000) return;
    const auto delta = live - uint32_t(ctx.r[8]);
    if (delta == 1024 * 1024 || delta == 512 * 1024 || delta == 256 * 1024 || delta == 128 * 1024) {
        // Both refill calls reload this key from the temporary loadout.
        PPC_ST32(ctx.r[11], live);
        ctx.r[8] = live;
    }
}
