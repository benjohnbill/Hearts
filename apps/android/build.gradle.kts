plugins {
    id("com.android.application") version "8.12.3" apply false
    id("com.android.library") version "8.12.3" apply false
    id("org.jetbrains.kotlin.android") version "2.2.20" apply false
    id("org.jetbrains.kotlin.plugin.compose") version "2.2.20" apply false
}

// Feature owners add Kotlin, resources and manifest entries in their module only.
configure(subprojects.filter { it.name != "app" }) {
    apply(plugin = "com.android.library")
    apply(plugin = "org.jetbrains.kotlin.android")
    apply(plugin = "org.jetbrains.kotlin.plugin.compose")
    extensions.configure<com.android.build.gradle.LibraryExtension> {
        namespace = "app.hearts.android.$name"
        compileSdk = 36
        buildToolsVersion = "36.1.0"
        defaultConfig { minSdk = 26 }
        buildFeatures { compose = true }
        compileOptions {
            sourceCompatibility = JavaVersion.VERSION_17
            targetCompatibility = JavaVersion.VERSION_17
        }
    }
    dependencies {
        add("implementation", "androidx.compose.material3:material3:1.4.0")
        if (name != "calendar") add("implementation", project(":calendar"))
    }
}
