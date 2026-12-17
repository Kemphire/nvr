{
  description = "NVR: Network Video Recorder";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = import nixpkgs { inherit system; };
      in
      {
        devShells.default = pkgs.mkShell {
          packages = with pkgs; [
            ffmpeg
            dejavu_fonts
            intel-media-driver
            mediamtx
            mpv
            pyrefly
            ruff

            (python314.withPackages (ps: [
              ps.aiofiles
              ps.onnx
              ps.onnxruntime
              ps.onnxslim
              ps.ultralytics
            ]))
          ];

          shellHook = ''
            export LIBVA_DRIVERS_PATH="${pkgs.intel-media-driver}/lib/dri"
            export LIBVA_DRIVER_NAME=iHD
          '';
        };
      }
    );
}
