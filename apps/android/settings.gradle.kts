pluginManagement {
    repositories {
        google { content { includeGroupByRegex("androidx.*|com\\.(android|google\\.testing).*") } }
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google { content { includeGroupByRegex("androidx.*|com\\.(android|google).*") } }
        mavenCentral()
    }
}
rootProject.name = "Hearts"
include(":app", ":calendar", ":delivery", ":place", ":voice", ":work", ":library")
