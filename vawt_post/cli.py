# -*- coding: utf-8 -*-
"""
VAWT CFD Post-Processor: Command Line Interface (CLI)
=====================================================
Headless command-line execution and parameter automation.
"""
from __future__ import annotations

import argparse
import sys
import traceback
from typing import List, Optional

from vawt_post.engine.config import Params, InputFiles, ConfigManager, FLUENT_DEFAULTS


def main(argv: Optional[List[str]] = None) -> int:
    if sys.platform == "win32" and (sys.stdout is None or sys.stderr is None):
        try:
            import ctypes
            if ctypes.windll.kernel32.AttachConsole(-1):
                if sys.stdout is None:
                    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
                if sys.stderr is None:
                    sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="VAWT CFD Post-Processor: Headless and GUI runner."
    )
    parser.add_argument("--cli", action="store_true", help="Run headlessly without opening the GUI")
    parser.add_argument("--list-presets", action="store_true", help="List all available turbine presets and exit")
    parser.add_argument("--preset", type=str, help="Load a named turbine preset (e.g. 'Generic 3-Blade VAWT')")

    # Files
    parser.add_argument("--total", type=str, help="Path to total rotor moment report file")
    parser.add_argument("--blade", nargs="*", default=[], help="Paths to individual blade moment report files")
    parser.add_argument("--shaft", type=str, help="Path to shaft moment report file")
    parser.add_argument("--fx", type=str, help="Path to force-x (thrust) report file")
    parser.add_argument("--fy", type=str, help="Path to force-y (side force) report file")

    # Output
    parser.add_argument("--out", type=str, default="results", help="Output directory")
    parser.add_argument("--prefix", type=str, default="VAWT_analysis", help="Output filename prefix")

    # Turbine & Operating Parameters (default=None so --preset and --omega overrides work reliably)
    parser.add_argument("--U", type=float, default=None, help="Free-stream speed (m/s) [default: 8.0]")
    parser.add_argument("--tsr", type=float, default=None, help="Tip speed ratio lambda (-) [default: 3.5 unless --omega given]")
    parser.add_argument("--omega", type=float, default=None, help="Rotor speed (rad/s); recomputes lambda")
    parser.add_argument("--R", type=float, default=None, help="Rotor radius (m) [default: 0.5]")
    parser.add_argument("--chord", type=float, default=None, help="Blade chord (m) [default: 0.06]")
    parser.add_argument("--blades", type=int, default=None, help="Number of blades (1 to 8) [default: 3]")
    parser.add_argument("--depth", type=float, default=None, help="2D depth reference (m)")
    parser.add_argument("--rho", type=float, default=None, help="Density (kg/m³)")
    parser.add_argument("--mu", type=float, default=None, help="Viscosity (Pa·s)")
    parser.add_argument("--theta0", type=float, default=None, help="Blade 1 azimuth at t=0 (deg)")
    parser.add_argument("--offsets", choices=["auto", "even"], default=None, help="Blade phasing mode")
    parser.add_argument("--sign", choices=["fixed", "auto", "+1", "-1"], default=None, help="Moment sign mode")
    parser.add_argument("--rotation-dir", dest="rotation_dir", choices=["ccw", "cw"], default=None, help="Rotor rotation direction")
    parser.add_argument("--azimuth-zero", dest="azimuth_zero", choices=["into_wind", "top", "front", "rear", "bottom"], default=None, help="Azimuth 0-deg reference position")
    parser.add_argument("--custom-revs", dest="custom_revs", type=str, default=None, help="Specific revolution(s) to analyze (e.g. '14-16')")
    parser.add_argument("--span", type=float, default=None, help="Blade span H (m) for 3D power scaling")
    parser.add_argument("--prior-source", dest="prior_source", type=str, default=None, help="Prior/backup folder or .zip archive for continuity stitching")
    parser.add_argument("--tol", type=float, default=None, help="Stability tolerance (%% Cp change)")
    parser.add_argument("--nstable", type=int, default=None, help="Number of trailing revolutions to report")
    parser.add_argument("--bin", type=float, default=None, help="Azimuth bin width (deg)")
    parser.add_argument("--dt", type=float, default=None, help="Fallback time step (s) if files lack flow-time")
    parser.add_argument("--no-timeseries", action="store_true", help="Skip writing full time series to Excel")
    parser.add_argument("--generate-multistage", type=str, metavar="OUT_DIR", help="Generate synthetic multi-stage test files and exit")
    parser.add_argument("--stage", nargs=2, action="append", metavar=("STEPS", "SHIFT_DEG"), help="Add simulation stage: e.g. --stage 2880 1.0 --stage 2880 0.5")

    args = parser.parse_args(argv)
    config_mgr = ConfigManager()

    if args.list_presets:
        presets = config_mgr.get_presets()
        print("\nAvailable Turbine Presets:")
        for name, data in presets.items():
            desc = data.get("description", "")
            print(f"  • {name}: {desc}")
        return 0

    if args.generate_multistage:
        from vawt_post.engine.synthetic import SimulationStage, generate_multistage_dataset
        stages = []
        if args.stage:
            for stg_steps, stg_deg in args.stage:
                stages.append(SimulationStage(n_steps=int(float(stg_steps)), deg_per_step=float(stg_deg)))
        p_gen = Params(
            U=args.U if args.U is not None else 8.0,
            tsr=args.tsr if args.tsr is not None else (None if args.omega is not None else 3.5),
            omega=args.omega,
            R=args.R if args.R is not None else 0.5,
            chord=args.chord if args.chord is not None else 0.06,
            n_blades=args.blades if args.blades is not None else 3,
        )
        _, _, info = generate_multistage_dataset(args.generate_multistage, p_gen, stages if stages else None)
        print(f"\nSuccessfully generated multi-stage simulation files in '{args.generate_multistage}':")
        for s_inf in info["stages"]:
            print(f"  • {s_inf['name']}: {s_inf['n_steps']:,} steps @ {s_inf['deg_per_step']:.2f}°/step ({s_inf['revolutions']:.2f} revs)")
        print(f"Total: {info['total_steps']:,} steps ({info['total_revolutions']:.2f} total revs)")
        return 0

    if not args.cli:
        try:
            print("Starting TurbineScope v4.1.1 (Qt 6 Desktop Application)...")
            from vawt_post.ui.splash import launch_with_splash
            launch_with_splash()
            return 0
        except Exception as exc:
            print(f"Error launching TurbineScope GUI: {exc}", file=sys.stderr)
            traceback.print_exc()
            return 1

    # Build Params
    p = None
    if args.preset:
        p = config_mgr.load_preset(args.preset)
        if not p:
            print(f"Error: Preset '{args.preset}' not found.")
            return 1
        # Override preset fields with any explicitly supplied CLI arguments
        override_map = {
            "U": args.U,
            "R": args.R,
            "chord": args.chord,
            "n_blades": args.blades,
            "depth": args.depth,
            "rho": args.rho,
            "mu": args.mu,
            "theta0": args.theta0,
            "offsets": args.offsets,
            "moment_sign": args.sign,
            "rotation_dir": args.rotation_dir,
            "azimuth_zero": args.azimuth_zero,
            "custom_revs": args.custom_revs,
            "span": args.span,
            "stable_tol": args.tol,
            "n_stable": args.nstable,
            "bin_deg": args.bin,
            "dt": args.dt,
        }
        for attr, val in override_map.items():
            if val is not None:
                setattr(p, attr, val)
        if args.omega is not None and args.tsr is None:
            p.omega = args.omega
            p.tsr = None
        elif args.tsr is not None and args.omega is None:
            p.tsr = args.tsr
            p.omega = None
        elif args.tsr is not None and args.omega is not None:
            p.tsr = args.tsr
            p.omega = args.omega
        if args.no_timeseries:
            p.write_timeseries = False
    if p is None:
        det_cli = {}
        try:
            import os as _os_cli
            from vawt_post.engine.parser import detect_folder_simulation_parameters
            _sample_f = args.total or (args.blade[0] if args.blade else None)
            if _sample_f and _os_cli.path.isfile(_sample_f):
                det_cli = detect_folder_simulation_parameters(_os_cli.path.dirname(_os_cli.path.abspath(_sample_f)))
        except Exception:
            det_cli = {}
        u_cli = args.U if args.U is not None else (det_cli.get("U") if det_cli.get("U") is not None else 8.0)
        r_cli = args.R if args.R is not None else (det_cli.get("R") if det_cli.get("R") is not None else 0.5)
        c_cli = args.chord if args.chord is not None else (det_cli.get("chord") if det_cli.get("chord") is not None else 0.06)
        nb_cli = args.blades if args.blades is not None else (int(det_cli["n_blades"]) if det_cli.get("n_blades") is not None else 3)
        om_cli = args.omega if args.omega is not None else (det_cli.get("omega") if args.tsr is None else None)
        eff_tsr = args.tsr if args.tsr is not None else (None if om_cli is not None else (det_cli.get("tsr") or 3.5))
        rot_cli = args.rotation_dir or det_cli.get("rotation_dir") or "ccw"
        th0_cli = args.theta0 if args.theta0 is not None else float(det_cli.get("theta0") or 0.0)
        p = Params(
            U=u_cli,
            tsr=eff_tsr,
            omega=om_cli,
            R=r_cli,
            chord=c_cli,
            n_blades=nb_cli,
            depth=args.depth if args.depth is not None else FLUENT_DEFAULTS["depth"],
            rho=args.rho if args.rho is not None else float(det_cli.get("rho") or FLUENT_DEFAULTS["rho"]),
            mu=args.mu if args.mu is not None else float(det_cli.get("mu") or FLUENT_DEFAULTS["mu"]),
            theta0=th0_cli,
            offsets=args.offsets if args.offsets is not None else "auto",
            moment_sign=args.sign if args.sign is not None else "fixed",
            rotation_dir=rot_cli,
            azimuth_zero=args.azimuth_zero if args.azimuth_zero is not None else "into_wind",
            custom_revs=args.custom_revs,
            span=args.span,
            stable_tol=args.tol if args.tol is not None else 5.0,
            n_stable=args.nstable if args.nstable is not None else 2,
            bin_deg=args.bin if args.bin is not None else 1.0,
            dt=args.dt if args.dt is not None else det_cli.get("dt"),
            write_timeseries=not args.no_timeseries,
            preset_name=args.preset
        )

    f = InputFiles(
        total=args.total,
        blades=list(args.blade),
        shaft=args.shaft,
        fx=args.fx,
        fy=args.fy,
        prior_source=args.prior_source,
    )

    def _cli_log(msg: str):
        if sys.stdout:
            try:
                print(msg, flush=True)
            except Exception:
                pass

    try:
        from vawt_post.engine.analysis import run_pipeline
        R = run_pipeline(p, f, args.out, args.prefix, log=_cli_log)
        res = R["res"]
        _cli_log("\nAnalysis Completed Successfully!")
        _cli_log(f"Reported Revolutions: {[r['k'] for r in R['sel']]}")
        _cli_log(f"Mean Cp: {res['cp_mean']:.4f}  |  Status: {'STABLE' if res['is_stable'] else 'NOT YET STABLE'}")
        _cli_log(f"Workbook: {R['xlsx']}")
        return 0
    except Exception as exc:
        if sys.stderr:
            try:
                print(f"Error during analysis: {exc}", file=sys.stderr, flush=True)
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
