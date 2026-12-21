dependencies {
    add("implementation", "com.google.firebase:firebase-messaging:24.1.2")
    add("testImplementation", "junit:junit:4.13.2")
    // Android's org.json is a stub in local JVM tests.
    add("testImplementation", "org.json:json:20240303")
}
