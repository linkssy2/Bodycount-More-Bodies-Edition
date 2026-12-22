using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows.Input;

namespace MoreBodies
{
    internal static class Controller
    {
        [StructLayout(LayoutKind.Sequential)]
        struct PadState
        {
            public uint Packet;
            public ushort Buttons;
            public byte LeftTrigger, RightTrigger;
            public short X, Y, RightX, RightY;
        }

        [DllImport("xinput1_4.dll", ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        static extern uint XInputGetState(uint index, out PadState state);

        static int player = -1;
        static long nextScan;
        static bool armed, unavailable;

        internal static Key Poll(bool active)
        {
            if (!active)
            {
                armed = false;
                player = -1;
                nextScan = 0;
                return Key.None;
            }
            if (unavailable || Stopwatch.GetTimestamp() < nextScan) return Key.None;
            try
            {
                PadState state;
                for (int i = 0; i < 4; ++i)
                {
                    if (player != -1 && player != i) continue;
                    if (XInputGetState((uint)i, out state) != 0) continue;
                    player = i;
                    return Input(state.Buttons, state.X, state.Y);
                }
                armed = false;
                player = -1;
                nextScan = Stopwatch.GetTimestamp() + Stopwatch.Frequency * 3 / 4;
            }
            catch (DllNotFoundException) { unavailable = true; }
            catch (EntryPointNotFoundException) { unavailable = true; }
            return Key.None;
        }

        static Key Input(int buttons, int x, int y)
        {
            // Require neutral on connect, focus gain and after each menu action.
            int tilt = Math.Max(Math.Abs(x), Math.Abs(y));
            if ((buttons & 0x300F) == 0 && tilt < 10000) armed = true;
            if (!armed) return Key.None;
            Key key;
            if ((buttons & 0x2000) != 0) key = Key.Escape;
            else if ((buttons & 0x1000) != 0) key = Key.Return;
            else if ((buttons & 1) != 0) key = Key.Up;
            else if ((buttons & 2) != 0) key = Key.Down;
            else if ((buttons & 4) != 0) key = Key.Left;
            else if ((buttons & 8) != 0) key = Key.Right;
            else if (tilt < 18000) return Key.None;
            else if (Math.Abs(y) == tilt) key = y > 0 ? Key.Up : Key.Down;
            else key = x < 0 ? Key.Left : Key.Right;
            armed = false;
            return key;
        }
    }
}
