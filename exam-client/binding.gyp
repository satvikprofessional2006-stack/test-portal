{
  "targets": [
    {
      "target_name": "mac-assessment",
      "sources": [
        "src/platform/macos/native/AssessmentBridge.mm"
      ],
      "include_dirs": [
        "<!@(node -p \"require('node-addon-api').include\")"
      ],
      "cflags!": [ "-fno-exceptions" ],
      "cflags_cc!": [ "-fno-exceptions" ],
      "xcode_settings": {
        "OTHER_CPLUSPLUSFLAGS": [
          "-std=c++20",
          "-stdlib=libc++",
          "-fobjc-arc"
        ],
        "OTHER_LDFLAGS": [
          "-framework Foundation",
          "-framework AutomaticAssessmentConfiguration",
          "-framework AppKit",
          "-framework Security",
          "-framework IOKit"
        ],
        "MACOSX_DEPLOYMENT_TARGET": "11.0",
        "GCC_ENABLE_CPP_EXCEPTIONS": "YES",
        "CLANG_CXX_LIBRARY": "libc++"
      },
      "conditions": [
        ['OS=="mac"', {
          "link_settings": {
            "libraries": [
              "-framework Foundation",
              "-framework AutomaticAssessmentConfiguration",
              "-framework AppKit",
              "-framework Security",
              "-framework IOKit"
            ]
          }
        }]
      ]
    }
  ]
}
