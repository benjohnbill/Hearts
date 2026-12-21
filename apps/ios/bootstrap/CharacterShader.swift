// Compiled once, off the main thread, so building Hearts does not require
// Xcode's optional Metal compiler. Vertex format is written by CharacterLab/export.cjs.
enum CharacterShader {
    static let source = """
    #include <metal_stdlib>
    using namespace metal;

    struct Vertex {
        short position[3];
        char normal[3];
        uchar material, spine, neck, red, green, blue, roughness, part, u, v, rig;
    };
    static_assert(sizeof(Vertex) == 20, "Invalid Character Lab vertex layout");

    struct Pose {
        float4x4 torso;
        float4x4 head;
        float4 thought;  // up, side, down, blink
        float4 face;     // gaze x, gaze y, speech weight, male
        float4 palette[12];
        float4 lips;       // half width, gap, round, seal
        float4 detail;     // curve, slant, teeth, tongue
        float4 expression; // smile, brow height, arch, cheek lift
        float4 articulated; // arm movement, horizontal camera offset
        float4x4 arms[8];  // upper arm, elbow crease, forearm, hand for each side
    };
    struct Pixel {
        float4 position [[position]];
        // On narrow lashes, seams and hair tips the pixel center can fall
        // outside the covered triangle. Interpolate at a covered point.
        half3 rgb [[centroid_no_perspective]];
    };

    // Interpolate in linear light, then encode before coverage is averaged with
    // transparent black. The resulting RGB stays premultiplied by coverage
    // when Core Animation composites the layer over the chat.
    half3 displayColor(float3 linear) {
        float3 c = saturate(linear);
        return half3(select(12.92f*c, 1.055f*powr(c, float3(1.f/2.4f))-.055f, c>.0031308f));
    }

    // CharacterLab.sliceLips on the exported 49 x 9 grids. Every band
    // shares the same seam, including while passing through a closed sound.
    float3 mouth(Vertex v, float3 origin, constant Pose &pose) {
        float u = float(v.u) / 24.0 - 1.0, t = float(v.v) / 8.0;
        float u2 = u*u, w = max(0.f, 1.f-u2), arc = powr(w, .71f);
        float3 thought = pose.thought.xyz;
        float smile = pose.expression.x, weight = pose.face.z;
        float rounding = pose.lips.z, seal = pose.lips.w;
        float rest = .084 + .067*smile - dot(thought,float3(.022,.013,.017));
        float x = mix(rest, pose.lips.x, weight) * u;
        float curve = .014 + .057*smile - dot(thought,float3(.020,.012,.020)) + pose.detail.x;
        float slant = pose.detail.y - .004*smile;
        float gap = pose.lips.y*powr(w, .71f-.206f*rounding)*(1+3.48*slant*u);
        float bow = sin(M_PI_F*abs(u)*1.74f);
        bow *= bow*.006*weight*(1-rounding)*arc;
        float line = curve*(u2-.15) + slant*u + .003*seal*arc;
        float top = line + gap*(.215+.13*rounding) - .4*bow;
        float bottom = top - gap;
        float rim = arc*(1+.23*rounding-.25*seal);
        float low = bottom+.004*arc, high = top-.003*arc;
        float height = max(0.f, high-low);
        float y = mix(bottom-.009f*rim, top+.01f*rim+bow, t);
        float z = .006-.61*x*x + (.013*rounding+.003*seal)*w;
        if (v.part==5) {
            z += .003*sin(M_PI_F*t);
        } else {
            if (pose.lips.y <= (v.part==6 ? .0071 : .008) || (v.part==8 && pose.detail.z<=.001))
                return float3(0,4.07,0);
            z += v.part==6 ? .007 : .009;
            if (v.part==6) y = mix(low,high,t);
            if (v.part==7) y = low + height*(.09+.34*pose.detail.w)*powr(max(0.f,1.f-1.61f*u2),.82f)*t;
            if (v.part==8) {
                float tooth = min(.55f, (.55f-.24f*pose.lips.y/.14f)*pose.detail.z);
                y = high - height*tooth*smoothstep(0.f,1.f,w*2.35f)*t;
            }
        }
        float turn = .129*thought.x-.145*thought.y;
        float dx = x*cos(turn)-y*sin(turn), dy = x*sin(turn)+y*cos(turn);
        origin.x += -.037*thought.x+.039*thought.y-.36*slant;
        origin.y += .007*thought.y-.006*thought.z;
        return origin + float3(dx, .935897*dy-.352274*z, .352274*dy+.935897*z);
    }

    float3 arm(Vertex v, float4 q, float2 weights, constant Pose &pose) {
        if (pose.articulated.x==0) return (pose.torso*q).xyz;
        uint start = (v.rig & 1) ? 0 : 4;
        float other = 1.f - weights.x - weights.y;
        if (v.rig<=2) {
            return (pose.torso*q).xyz*other + (pose.arms[start]*q).xyz*weights.x
                 + (pose.arms[start+1]*q).xyz*weights.y;
        }
        return (pose.arms[start+1]*q).xyz*weights.x + (pose.arms[start+2]*q).xyz*weights.y
             + (pose.arms[start+3]*q).xyz*other;
    }

    float3 lit(float3 normal, float3 albedo, float roughness) {
        if (roughness == 0) return albedo;
        float3 n = normal;
        float3 view = float3(0,.077,.997);
        if (dot(n,view)<0) n = -n;
        float3 light = 1.24f*mix(float3(1,.776,.680),float3(1,.956,.939),n.y*.5f+.5f);
        const float3 directions[] = {float3(-4.8,6.7,6.5),float3(4,2.35,4),float3(3.2,4.7,-4.5),float3(-4,2.7,-4)};
        const float3 intensities[] = {float3(1.91,1.76,1.62),float3(.726,.74,.78),float3(1.58,1.46,1.36),float3(.61,.58,.559)};
        float a2 = max(.006f,powr(roughness,4.f)), nv = saturate(dot(n,view));
        float3 specular = 0;
        for(int i=0;i<4;i++) {
            float3 l=normalize(directions[i]);
            float nl=saturate(dot(n,l)), nh=saturate(dot(n,normalize(l+view)));
            float denom = 1 + nh*nh*(a2-1);
            float vis=.5f / max(.0001f, nl*sqrt(nv*nv*(1-a2)+a2) + nv*sqrt(nl*nl*(1-a2)+a2));
            specular += intensities[i]*nl*vis*a2/(denom*denom);
            light += intensities[i]*nl;
        }
        return (albedo * light + .04f * specular) / M_PI_F;
    }

    vertex Pixel characterVertex(uint id [[vertex_id]], device const Vertex *vertices [[buffer(0)]],
                                 constant Pose &pose [[buffer(1)]]) {
        Vertex v = vertices[id];
        float3 p = float3(v.position[0], v.position[1], v.position[2])/4096.0;
        float3 n = float3(v.normal[0], v.normal[1], v.normal[2])/127.0;
        float3 thought = pose.thought.xyz;
        float blink = pose.thought.w, male = pose.face.w, side = sign(p.x);
        if (v.part == 1 || v.part == 2) {
            if (v.part == 2) {
                p.x += .023 * pose.face.x;
                p.y -= .010 * pose.face.y;
                p.z -= side * .00828 * pose.face.x;
            }
            p.y += pose.expression.w * smoothstep(0.f, .234f, 4.375f-p.y);
            p.x = mix(p.x,.477f*side,.027f*male);
            p.y = 4.375+(p.y-4.375)*(1-.073*male)*(1-blink);
            if (blink > .836) p.z = 0;
        } else if (v.part == 3) {
            if (blink <= .836) p.z = 0;
        } else if (v.part == 4) {
            float angle = side*(dot(thought, float3(.145,-.077,.115))-.085*pose.expression.x);
            p.y += (.019*pose.expression.x + pose.expression.y + side*pose.expression.z)/(1+.48*male);
            p.y = 4.753+(p.y-4.753)*(1+.48*male) + (p.x-.477*side)*angle
                + dot(thought, side>0 ? float3(.058,-.024,-.037) : float3(-.019,.054,-.037));
        } else if (v.part >= 5) {
            p = mouth(v,p,pose);
        } else if (v.rig==5) {
            float chin = smoothstep(0.f,.19f,4.066f-p.y)*smoothstep(0.f,.52f,p.z+.17f)
                       * smoothstep(0.f,.57f,.83f-abs(p.x));
            p.yz -= pose.lips.y*chin*float2(.205,.043);
        }
        float2 weights = float2(v.spine,v.neck)/255.0;
        float4 q = float4(p,1);
        float4 r = float4(n,0);
        float3 world;
        if (v.rig>=1 && v.rig<=4) {
            world = arm(v,q,weights,pose);
            n = arm(v,r,weights,pose);
        } else {
            world = p*(1-weights.x-weights.y) + (pose.torso*q).xyz*weights.x + (pose.head*q).xyz*weights.y;
            n = n*(1-weights.x-weights.y) + (pose.torso*r).xyz*weights.x + (pose.head*r).xyz*weights.y;
        }
        float3 tint = float3(v.red,v.green,v.blue)/255.0;
        tint = select(tint/12.92f, powr((tint+.055f)/1.055f,float3(2.4)), tint>.04045f);
        float3 color = lit(length_squared(n) > .001 ? normalize(n) : float3(0,0,1),
                           tint * pose.palette[v.material].rgb, float(v.roughness)/255.0);
        float y = world.y-3.02;
        Pixel out;
        out.position = float4((world.x + pose.articulated.y)/\(CharacterProjection.halfWidth)f,
                              (.997*y-.077*world.z)/\(CharacterProjection.halfHeight)f,
                              .5-(.077*y+.997*world.z)*.2, 1);
        out.rgb = half3(color);
        return out;
    }

    fragment half4 characterFragment(Pixel in [[stage_in]]) {
        return half4(displayColor(float3(in.rgb)), 1);
    }
    """
}
