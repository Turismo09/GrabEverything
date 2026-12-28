plugins {
    id("com.android.application")
    id("com.chaquo.python")
}

val top = rootDir.parentFile
val version = Regex("""VERSION = "([\d.]+)"""").find(File(top, "engine.py").readText())!!.groupValues[1]
val emulator = providers.gradleProperty("emulator").isPresent  // github tests it in one, phones don't need this part
val key = System.getenv("ANDROID_KEY_FILE")

android {
    namespace = "io.github.turismo09.grab"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.turismo09.grab"
        minSdk = 29
        targetSdk = 36
        versionName = version
        versionCode = version.split(".").let { it[0].toInt() * 100 + it[1].toInt() }
        ndk {
            abiFilters += if (emulator) listOf("x86_64") else listOf("arm64-v8a")
        }
    }

    signingConfigs {
        if (key != null) create("grab") {
            storeFile = file(key)
            storePassword = System.getenv("ANDROID_KEY_PASSWORD")
            keyAlias = "grab"
            keyPassword = System.getenv("ANDROID_KEY_PASSWORD")
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName(if (key != null) "grab" else "debug")
        }
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true  // ffmpeg has to be a real file to run
            keepDebugSymbols += "**/libff*.so"
        }
    }

    lint {
        checkReleaseBuilds = false
    }
}

// the same files the pc version uses
val python = tasks.register<Sync>("copyPython") {
    from(top) {
        include("engine.py", "convert.py", "compress.py", "spotify.py", "updater.py", "art.py", "brands.py", "check.py")
    }
    from(File(top, "phone")) {
        include("phone.py", "solver.py", "droid.py", "page/**")
    }
    into(layout.buildDirectory.dir("grab-python"))
}

chaquopy {
    defaultConfig {
        version = "3.13"
        pip {
            install("yt-dlp[default]")
            install("pillow")
            install("openpyxl")
        }
    }
    sourceSets {
        getByName("main") {
            srcDir(python.map { it.destinationDir })
        }
    }
}

tasks.matching { it.name.endsWith("PythonSources") }.configureEach { dependsOn(python) }

if (!file("src/main/jniLibs").exists()) throw GradleException("run android/get.py first, it gets ffmpeg")
