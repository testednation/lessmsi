class Lessmsi < Formula
  desc "Native C/C++ utility to view, audit, diff, extract, and edit MSI/MSM/MSP files"
  homepage "https://github.com/testednation/lessmsiextended"
  url "https://github.com/testednation/lessmsiextended/archive/refs/tags/v3.4.0.tar.gz"
  sha256 "dfccd4b7ee2e508a3ac9d29fc5c2a0183c55138a1081cbc99b2de47abc86f5de"
  license "MIT"
  head "https://github.com/testednation/lessmsiextended.git", branch: "master"

  depends_on "cmake" => :build

  def install
    system "cmake", "-S", ".", "-B", "build",
           "-DCMAKE_BUILD_TYPE=Release",
           "-DLESSMSI_BUILD_TESTS=OFF",
           *std_cmake_args
    system "cmake", "--build", "build", "--parallel"
    bin.install "build/lessmsi"
    lib.install Dir["build/liblessmsi*.dylib", "build/liblessmsi*.so*"]
    (include/"lessmsi").install "include/lessmsi/lessmsi_c.h"
  end

  test do
    assert_match "lessmsi #{version}", shell_output("#{bin}/lessmsi --version")
  end
end
