# whisper.cpp (ggml, la dictée) compilé pour tous les PC visés, pas pour le processeur de la machine qui construit.
# Sans cela, ggml s'optimise pour elle (GGML_NATIVE) : construit sur un runner de GitHub, piston.exe pouvait
# utiliser des instructions (AVX-512, SVE…) qu'un PC ordinaire n'a pas, et planter à la première dictée.
#
# Lu après chaque project() de whisper.cpp (CMAKE_PROJECT_INCLUDE, donné par plateformes/windows/construire.ps1 ;
# whisper-rs-sys transmet à CMake les variables CMAKE_*), donc avant les option() de ggml, qui gardent ces
# valeurs. Le socle choisi est vérifié à l'exécution avant de dicter (app/src/dictee.rs, processeur_compatible).
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_CPU_ALL_VARIANTS OFF CACHE BOOL "" FORCE)

if (CMAKE_SYSTEM_PROCESSOR MATCHES "^(ARM64|arm64|aarch64|AARCH64)$")
  # armv8.2 avec dotprod et fp16 (profil du Cortex-A75) : le Snapdragon 850, minimum de Windows 11 sur ARM, et
  # tous les suivants. clang-cl accepte -mcpu ; sans GGML_CPU_ARM_ARCH, ggml n'ajoute pas de -march à lui.
  set(GGML_CPU_ARM_ARCH "" CACHE STRING "" FORCE)
  if (CMAKE_C_COMPILER_ID STREQUAL "Clang")
    add_compile_options(-mcpu=cortex-a75)
  endif()
else()
  # AVX2, FMA et F16C : tout processeur que Windows 11 accepte (Intel 8e génération, AMD Zen+ et plus récents).
  foreach(option GGML_SSE42 GGML_AVX GGML_AVX2 GGML_BMI2 GGML_FMA GGML_F16C)
    set(${option} ON CACHE BOOL "" FORCE)
  endforeach()
  foreach(option GGML_AVX_VNNI GGML_AVX512 GGML_AVX512_VBMI GGML_AVX512_VNNI GGML_AVX512_BF16
                 GGML_AMX_TILE GGML_AMX_INT8 GGML_AMX_BF16)
    set(${option} OFF CACHE BOOL "" FORCE)
  endforeach()
endif()
