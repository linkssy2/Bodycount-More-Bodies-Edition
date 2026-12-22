#include "cpu/ppc_ops.h"

void BodycountMissionSelect(PPCContext& ctx, uint8_t*) {
    // Bodycount Mode builds one row per scanned mission. Only extend the
    // menu's last visible index, leaving campaign progress and scores intact.
    const uint32_t count = ctx.r[6];
    if (count && count <= 17) ctx.r[22] = count - 1;
}
