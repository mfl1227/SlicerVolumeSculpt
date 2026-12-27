cmake_minimum_required(VERSION 3.28.0...3.28.0 FATAL_ERROR)

project(VolumeSculpt)

set(EXTENSION_HOMEPAGE "https://github.com/mfl1227/SlicerVolumeSculpt")
set(EXTENSION_CATEGORY "Segmentation")
set(EXTENSION_CONTRIBUTORS "mfl1227")
set(EXTENSION_DESCRIPTION "Draw a lasso on a 3D volume rendering to keep or remove voxels. Review the result in an independent preview and export an editable segment.")
set(EXTENSION_ICONURL "https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/VolumeSculpt/Resources/Icons/VolumeSculpt.png")
set(EXTENSION_SCREENSHOTURLS "https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/HeadSteps.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/HeadNotch.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/HeadWave.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/Remove.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/Direct.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/Lasso.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/Keep.png https://raw.githubusercontent.com/mfl1227/SlicerVolumeSculpt/main/Docs/Segment.png")
set(EXTENSION_STATUS "1.1.0-rc.2")
set(EXTENSION_KEYWORDS "volume rendering lasso segmentation sculpt")
# Both module dependencies ship with Slicer.
set(EXTENSION_DEPENDS "NA")

find_package(Slicer REQUIRED)
include(${Slicer_USE_FILE})

add_subdirectory(VolumeSculpt)

install(FILES LICENSE.txt README_CN.md README.md CHANGELOG.md
  DESTINATION "${Slicer_INSTALL_SHARE_DIR}/VolumeSculpt" COMPONENT Runtime)
install(DIRECTORY Docs DESTINATION "${Slicer_INSTALL_SHARE_DIR}/VolumeSculpt" COMPONENT Runtime)

include(${Slicer_EXTENSION_GENERATE_CONFIG})
include(${Slicer_EXTENSION_CPACK})
