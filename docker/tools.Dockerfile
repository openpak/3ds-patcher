# OpenPak nn-nimbus build image.
#
# The upstream devkitARM image ships the compiler, libctru, citro2d, tex3ds and
# picasso, but not every host tool the Nimbus build calls: makerom and bannertool
# (the CIA), armips and flips (the sysmodule IPS patches), 3gxtool (the plugin)
# and CTRPluginFramework (the library the plugin links). This image adds them,
# each from its upstream source, so a build needs nothing installed by hand.

FROM devkitpro/devkitarm:latest

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates python3 xz-utils zip \
 && rm -rf /var/lib/apt/lists/*

# makerom — packs the CIA (Project_CTR)
RUN git clone --depth=1 https://github.com/3DSGuy/Project_CTR /var/tmp/Project_CTR \
 && make -C /var/tmp/Project_CTR/makerom deps \
 && make -C /var/tmp/Project_CTR/makerom -j"$(nproc)" \
 && cp /var/tmp/Project_CTR/makerom/bin/makerom /opt/devkitpro/tools/bin/ \
 && rm -rf /var/tmp/Project_CTR

# bannertool — builds the CIA banner (maintained fork of Steveice10's)
RUN git clone --depth=1 https://github.com/carstene1ns/3ds-bannertool /var/tmp/bannertool \
 && cmake -S /var/tmp/bannertool -B /var/tmp/bannertool/build -DCMAKE_BUILD_TYPE=Release \
 && cmake --build /var/tmp/bannertool/build -j"$(nproc)" \
 && cp /var/tmp/bannertool/build/bannertool /opt/devkitpro/tools/bin/ \
 && rm -rf /var/tmp/bannertool

# armips — assembles the sysmodule patches
RUN git clone --depth=1 --recursive https://github.com/Kingcom/armips /var/tmp/armips \
 && cmake -S /var/tmp/armips -B /var/tmp/armips/build -DCMAKE_BUILD_TYPE=Release \
 && cmake --build /var/tmp/armips/build -j"$(nproc)" \
 && cp /var/tmp/armips/build/armips /opt/devkitpro/tools/bin/ \
 && rm -rf /var/tmp/armips

# flips — makes the IPS patches from original and patched code
RUN git clone --depth=1 https://github.com/Alcaro/Flips /var/tmp/Flips \
 && TARGET=cli make -C /var/tmp/Flips -j"$(nproc)" \
 && cp /var/tmp/Flips/flips /opt/devkitpro/tools/bin/ \
 && rm -rf /var/tmp/Flips

# 3gxtool — turns the plugin ELF into a .3gx (pinned to v1.3 / 3GX$0002)
RUN git clone https://gitlab.com/thepixellizeross/3gxtool /var/tmp/3gxtool \
 && git -C /var/tmp/3gxtool checkout 57e3160ab72d8533a2f0601efdc8a149b4825ea5 \
 && git -C /var/tmp/3gxtool submodule update --init --recursive \
 && cmake -S /var/tmp/3gxtool -B /var/tmp/3gxtool/build -DCMAKE_BUILD_TYPE=Release \
 && cmake --build /var/tmp/3gxtool/build -j"$(nproc)" \
 && cp /var/tmp/3gxtool/build/3gxtool /opt/devkitpro/tools/bin/ \
 && rm -rf /var/tmp/3gxtool

# CTRPluginFramework — the library the Nimbus plugin links against (pinned to pre-3GX$0003).
# Full clone (not shallow): the build stamps itself with `git describe`.
# Serial on purpose: its Makefile races the debug and release libs on
# libcwav.a under -j.
RUN git clone https://gitlab.com/thepixellizeross/ctrpluginframework /var/tmp/ctrpf \
 && git -C /var/tmp/ctrpf checkout 49607a98531e01fd2f59990159c2cc15fb236e36 \
 && git -C /var/tmp/ctrpf submodule update --init --recursive \
 && sed -i "s/-Wall -Werror/-Wall/" /var/tmp/ctrpf/Library/Makefile \
 && make -C /var/tmp/ctrpf/Library install \
 && rm -rf /var/tmp/ctrpf
