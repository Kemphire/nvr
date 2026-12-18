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
        ultralytics = pkgs.python314Packages.ultralytics.overridePythonAttrs (old: rec {
          version = "8.4.80";

          src = pkgs.fetchPypi {
            pname = "ultralytics";
            inherit version;
            hash = "sha256-2d1CXCEvoaUagzeZkwVK4vpYBiaOxIkUEvEAoVlBmzQ=";
          };

          dependencies = old.dependencies ++ [
            pkgs.python314Packages.nvidia-ml-py
          ];

          meta = old.meta // {
            changelog = "https://github.com/ultralytics/ultralytics/releases/tag/v${version}";
          };

          doCheck = false;
        });
      in
      {
        devShells.default = pkgs.mkShell {
          packages = with pkgs; [
            ffmpeg
            dejavu_fonts
            intel-media-driver
            mediamtx
            prometheus
            mpv
            pyrefly
            ruff
            nodejs

            (python314.withPackages (ps: [
              ps.aiofiles
              ps.onnx
              ps.onnxruntime
              ps.onnxslim
              ps.prometheus-client
              ps.rich
              ultralytics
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
