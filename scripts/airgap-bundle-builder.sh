#!/bin/bash
set -euo pipefail

# =============================================================================
# Confidential Containers Operator Airgap Bundle Builder
# =============================================================================
# This script automates the complete airgap deployment process for the
# Confidential Containers Operator, including building, bundling, and
# uploading to JFrog Artifactory.
#
# Usage: ./airgap-bundle-builder.sh [config|build|deploy]
# =============================================================================

# Configuration Variables - Customize these for your environment
# =============================================================================

# Version Configuration
export CC_OPERATOR_VERSION="${CC_OPERATOR_VERSION:-v0.15.0}"
export CC_OPERATOR_COMMIT="${CC_OPERATOR_COMMIT:-8ff867b5a9961894daed36cfd56cc847fda477ca}"
export KATA_VERSION="${KATA_VERSION:-3.19.1}"

# JFrog Artifactory Configuration
export ARTIFACTORY_URL="${ARTIFACTORY_URL:-https://your-artifactory.company.com}"
export ARTIFACTORY_REPO="${ARTIFACTORY_REPO:-confidential-containers}"
export ARTIFACTORY_USERNAME="${ARTIFACTORY_USERNAME:-}"
export ARTIFACTORY_PASSWORD="${ARTIFACTORY_PASSWORD:-}"
export ARTIFACTORY_API_KEY="${ARTIFACTORY_API_KEY:-}"

# Registry Configuration (without protocol)
export REGISTRY_HOST="${REGISTRY_HOST:-your-artifactory.company.com}"
export REGISTRY_NAMESPACE="${REGISTRY_NAMESPACE:-confidential-containers}"

# Build Configuration
export WORK_DIR="${WORK_DIR:-$(pwd)/airgap-build}"
export BUNDLE_DIR="${BUNDLE_DIR:-${WORK_DIR}/airgap-bundle}"
export GO_VERSION="${GO_VERSION:-1.23.3}"
export ALPINE_VERSION="${ALPINE_VERSION:-3.18}"

# Component Versions
export COCO_CONTAINERD_VERSION="${COCO_CONTAINERD_VERSION:-1.6.8.2}"
export OFFICIAL_CONTAINERD_VERSION="${OFFICIAL_CONTAINERD_VERSION:-1.7.7}"
export VFIO_GPU_CONTAINERD_VERSION="${VFIO_GPU_CONTAINERD_VERSION:-1.7.0.0}"
export NYDUS_SNAPSHOTTER_VERSION="${NYDUS_SNAPSHOTTER_VERSION:-v0.15.2}"

# Kubernetes Configuration
export TARGET_NAMESPACE="${TARGET_NAMESPACE:-confidential-containers-system}"
export WORKER_NODE_LABEL="${WORKER_NODE_LABEL:-node.kubernetes.io/worker}"

# Deployment Configuration
export ENABLE_PEERPODS="${ENABLE_PEERPODS:-false}"
export ENABLE_ENCLAVE_CC="${ENABLE_ENCLAVE_CC:-false}"
export DEPLOY_TIMEOUT="${DEPLOY_TIMEOUT:-600s}"

# =============================================================================
# Helper Functions
# =============================================================================

log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $*" >&2
}

error() {
    log "ERROR: $*"
    exit 1
}

check_prerequisites() {
    log "Checking prerequisites..."
    
    # Check required tools
    local required_tools=("docker" "git" "make" "kubectl" "jq" "curl" "tar" "gzip")
    for tool in "${required_tools[@]}"; do
        if ! command -v "$tool" &> /dev/null; then
            error "Required tool '$tool' is not installed"
        fi
    done
    
    # Check Go version
    if ! go version | grep -q "$GO_VERSION"; then
        log "WARNING: Go version mismatch. Expected: $GO_VERSION, Found: $(go version)"
    fi
    
    # Check Docker daemon
    if ! docker info &> /dev/null; then
        error "Docker daemon is not running"
    fi
    
    # Validate Artifactory configuration
    if [[ -z "$ARTIFACTORY_URL" || -z "$REGISTRY_HOST" ]]; then
        error "Artifactory configuration is incomplete. Please set ARTIFACTORY_URL and REGISTRY_HOST"
    fi
    
    log "Prerequisites check completed successfully"
}

setup_authentication() {
    log "Setting up Artifactory authentication..."
    
    if [[ -n "$ARTIFACTORY_API_KEY" ]]; then
        echo "$ARTIFACTORY_API_KEY" | docker login "$REGISTRY_HOST" --username "$ARTIFACTORY_USERNAME" --password-stdin
    elif [[ -n "$ARTIFACTORY_PASSWORD" ]]; then
        echo "$ARTIFACTORY_PASSWORD" | docker login "$REGISTRY_HOST" --username "$ARTIFACTORY_USERNAME" --password-stdin
    else
        log "WARNING: No Artifactory credentials provided. Assuming Docker is already authenticated."
    fi
}

prepare_workspace() {
    log "Preparing workspace at $WORK_DIR..."
    
    # Create work directories
    mkdir -p "$WORK_DIR" "$BUNDLE_DIR"/{images,manifests,scripts}
    cd "$WORK_DIR"
    
    # Clone or update repository
    if [[ ! -d "operator" ]]; then
        log "Cloning operator repository..."
        git clone https://github.com/confidential-containers/operator.git
    fi
    
    cd operator
    
    # Checkout specific version
    log "Checking out version $CC_OPERATOR_VERSION..."
    git fetch --tags
    git checkout "$CC_OPERATOR_VERSION"
    
    # Verify commit hash
    local current_commit=$(git rev-parse HEAD)
    if [[ "$current_commit" != "$CC_OPERATOR_COMMIT" ]]; then
        log "WARNING: Commit hash mismatch. Expected: $CC_OPERATOR_COMMIT, Found: $current_commit"
    fi
    
    # Set version variables
    export VERSION="$CC_OPERATOR_VERSION"
    export RELEASE_VERSION="$CC_OPERATOR_VERSION"
}

build_operator_images() {
    log "Building operator images..."
    cd "$WORK_DIR/operator"
    
    local registry_prefix="$REGISTRY_HOST/$REGISTRY_NAMESPACE"
    
    # Build main operator image
    log "Building main operator image..."
    make docker-build IMG="${registry_prefix}/operator:${CC_OPERATOR_VERSION}"
    
    # Build peerpods variant if enabled
    if [[ "$ENABLE_PEERPODS" == "true" ]]; then
        log "Building peerpods operator image..."
        make docker-build IMG="${registry_prefix}/operator-peerpods:${CC_OPERATOR_VERSION}" PEERPODS=1
    fi
    
    # Build bundle image
    log "Building bundle image..."
    make bundle IMG="${registry_prefix}/operator:${CC_OPERATOR_VERSION}"
    make bundle-build BUNDLE_IMG="${registry_prefix}/operator-bundle:${CC_OPERATOR_VERSION}"
    
    # Build catalog image
    log "Building catalog image..."
    make catalog-build CATALOG_IMG="${registry_prefix}/operator-catalog:${CC_OPERATOR_VERSION}"
    
    log "Operator images built successfully"
}

build_payload_images() {
    log "Building payload images..."
    cd "$WORK_DIR/operator/install/pre-install-payload"
    
    local registry_prefix="$REGISTRY_HOST/$REGISTRY_NAMESPACE"
    
    # Build requirements payload
    log "Building requirements payload..."
    make reqs-image \
        registry="${registry_prefix}/reqs-payload" \
        COCO_CONTAINERD_VERSION="$COCO_CONTAINERD_VERSION" \
        OFFICIAL_CONTAINERD_VERSION="$OFFICIAL_CONTAINERD_VERSION" \
        VFIO_GPU_CONTAINERD_VERSION="$VFIO_GPU_CONTAINERD_VERSION" \
        NYDUS_SNAPSHOTTER_VERSION="$NYDUS_SNAPSHOTTER_VERSION"
    
    cd "$WORK_DIR/operator"
    log "Payload images built successfully"
}

pull_external_images() {
    log "Pulling external dependencies..."
    
    # Create image list
    cat > "$WORK_DIR/image-list.txt" << EOF
golang:${GO_VERSION}
golang:1.23
alpine:${ALPINE_VERSION}
gcr.io/distroless/static:nonroot
quay.io/kata-containers/kata-deploy:${KATA_VERSION}
quay.io/kata-containers/kata-deploy:stable
quay.io/operator-framework/scorecard-test:v1.12.0
registry:2
registry:2.8.1
docker.io/huaijin20191223/scratch-base:v1.8
EOF
    
    # Add enclave-cc image if enabled
    if [[ "$ENABLE_ENCLAVE_CC" == "true" ]]; then
        echo "quay.io/confidential-containers/runtime-payload:enclave-cc-HW-cc-kbc-v0.11.0" >> "$WORK_DIR/image-list.txt"
    fi
    
    # Verify image availability
    log "Verifying image availability..."
    curl -sf "https://quay.io/v2/kata-containers/kata-deploy/tags/list" | jq -r '.tags[] | select(. == "stable" or . == "'$KATA_VERSION'")' || true
    curl -sf "https://quay.io/v2/confidential-containers/reqs-payload/tags/list" | jq -r '.tags[] | select(. == "latest")' || true
    
    # Pull all images
    while IFS= read -r image; do
        [[ -z "$image" || "$image" =~ ^# ]] && continue
        log "Pulling $image..."
        docker pull "$image"
    done < "$WORK_DIR/image-list.txt"
    
    log "External images pulled successfully"
}

save_images() {
    log "Saving images to archive..."
    
    local registry_prefix="$REGISTRY_HOST/$REGISTRY_NAMESPACE"
    local images_dir="$BUNDLE_DIR/images"
    
    # Verify built images exist
    log "Verifying built images..."
    docker images | grep "$REGISTRY_NAMESPACE/operator" | grep "$CC_OPERATOR_VERSION" || error "Operator images not found"
    docker images | grep "$REGISTRY_NAMESPACE/reqs-payload" | grep "latest" || error "Payload images not found"
    
    # Save built images
    log "Saving operator images..."
    docker save "${registry_prefix}/operator:${CC_OPERATOR_VERSION}" | gzip > "$images_dir/operator.tar.gz"
    docker save "${registry_prefix}/operator-bundle:${CC_OPERATOR_VERSION}" | gzip > "$images_dir/operator-bundle.tar.gz"
    docker save "${registry_prefix}/operator-catalog:${CC_OPERATOR_VERSION}" | gzip > "$images_dir/operator-catalog.tar.gz"
    docker save "${registry_prefix}/reqs-payload:latest" | gzip > "$images_dir/reqs-payload-latest.tar.gz"
    docker save "${registry_prefix}/reqs-payload:${CC_OPERATOR_COMMIT}" | gzip > "$images_dir/reqs-payload-commit.tar.gz" 2>/dev/null || true
    
    # Save peerpods image if built
    if [[ "$ENABLE_PEERPODS" == "true" ]]; then
        docker save "${registry_prefix}/operator-peerpods:${CC_OPERATOR_VERSION}" | gzip > "$images_dir/operator-peerpods.tar.gz"
    fi
    
    # Save external dependencies
    log "Saving external dependencies..."
    while IFS= read -r image; do
        [[ -z "$image" || "$image" =~ ^# ]] && continue
        local filename=$(echo "$image" | tr '/' '_' | tr ':' '_')
        log "Saving $image as ${filename}.tar.gz..."
        docker save "$image" | gzip > "$images_dir/${filename}.tar.gz"
    done < "$WORK_DIR/image-list.txt"
    
    # Generate image manifest
    cat > "$images_dir/image-manifest.txt" << EOF
# Confidential Containers Operator Airgap Bundle
# Version: ${CC_OPERATOR_VERSION}
# Commit: ${CC_OPERATOR_COMMIT}
# Build Date: $(date -u +"%Y-%m-%d %H:%M:%S UTC")

# Built Images
${registry_prefix}/operator:${CC_OPERATOR_VERSION}
${registry_prefix}/operator-bundle:${CC_OPERATOR_VERSION}
${registry_prefix}/operator-catalog:${CC_OPERATOR_VERSION}
${registry_prefix}/reqs-payload:latest
${registry_prefix}/reqs-payload:${CC_OPERATOR_COMMIT}
EOF
    
    if [[ "$ENABLE_PEERPODS" == "true" ]]; then
        echo "${registry_prefix}/operator-peerpods:${CC_OPERATOR_VERSION}" >> "$images_dir/image-manifest.txt"
    fi
    
    # Add runtime images to manifest
    cat >> "$images_dir/image-manifest.txt" << EOF

# Runtime Images
quay.io/kata-containers/kata-deploy:${KATA_VERSION}
quay.io/kata-containers/kata-deploy:stable
EOF
    
    if [[ "$ENABLE_ENCLAVE_CC" == "true" ]]; then
        echo "quay.io/confidential-containers/runtime-payload:enclave-cc-HW-cc-kbc-v0.11.0" >> "$images_dir/image-manifest.txt"
    fi
    
    # Add base images to manifest
    cat >> "$images_dir/image-manifest.txt" << EOF

# Base Images
golang:${GO_VERSION}
golang:1.23
alpine:${ALPINE_VERSION}
gcr.io/distroless/static:nonroot
registry:2
registry:2.8.1
quay.io/operator-framework/scorecard-test:v1.12.0
docker.io/huaijin20191223/scratch-base:v1.8
EOF
    
    log "Images saved successfully"
}

generate_manifests() {
    log "Generating Kubernetes manifests..."
    cd "$WORK_DIR/operator"
    
    local manifests_dir="$BUNDLE_DIR/manifests"
    
    # Generate kustomize binary if needed
    make kustomize
    
    # Copy configuration directories
    cp -r config/ "$manifests_dir/"
    cp -r bundle/ "$manifests_dir/"
    
    # Generate specific manifests
    ./bin/kustomize build config/release > "$manifests_dir/operator-release.yaml"
    ./bin/kustomize build config/samples/ccruntime/base > "$manifests_dir/ccruntime-default.yaml"
    
    if [[ "$ENABLE_ENCLAVE_CC" == "true" ]]; then
        ./bin/kustomize build config/samples/enclave-cc/base > "$manifests_dir/ccruntime-enclave-cc.yaml"
    fi
    
    log "Manifests generated successfully"
}

create_deployment_scripts() {
    log "Creating deployment scripts..."
    
    local scripts_dir="$BUNDLE_DIR/scripts"
    
    # Create load-images script
    cat > "$scripts_dir/load-images.sh" << 'EOF'
#!/bin/bash
set -euo pipefail

# JFrog Artifactory Image Loader
REGISTRY=${REGISTRY:-"your-artifactory.company.com"}
REGISTRY_NAMESPACE=${REGISTRY_NAMESPACE:-"confidential-containers"}
IMAGES_DIR=${IMAGES_DIR:-"./images"}
ARTIFACTORY_USERNAME=${ARTIFACTORY_USERNAME:-""}
ARTIFACTORY_PASSWORD=${ARTIFACTORY_PASSWORD:-""}
ARTIFACTORY_API_KEY=${ARTIFACTORY_API_KEY:-""}

log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $*"
}

# Setup authentication
if [[ -n "$ARTIFACTORY_API_KEY" ]]; then
    echo "$ARTIFACTORY_API_KEY" | docker login "$REGISTRY" --username "$ARTIFACTORY_USERNAME" --password-stdin
elif [[ -n "$ARTIFACTORY_PASSWORD" ]]; then
    echo "$ARTIFACTORY_PASSWORD" | docker login "$REGISTRY" --username "$ARTIFACTORY_USERNAME" --password-stdin
fi

log "Loading images to Artifactory registry: $REGISTRY"

# Load and push images
for image_file in "$IMAGES_DIR"/*.tar.gz; do
    if [[ -f "$image_file" ]]; then
        log "Loading $(basename "$image_file")..."
        
        # Load image
        loaded_images=$(docker load < "$image_file" | grep "Loaded image" | awk '{print $NF}')
        
        for loaded_image in $loaded_images; do
            if [[ -n "$loaded_image" ]]; then
                # Determine new tag based on original registry
                if [[ "$loaded_image" =~ ^(quay\.io|gcr\.io|docker\.io)/ ]]; then
                    # External image - mirror structure
                    new_tag="$REGISTRY/$REGISTRY_NAMESPACE/$(echo "$loaded_image" | cut -d'/' -f2-)"
                else
                    # Already has correct registry prefix
                    new_tag="$loaded_image"
                fi
                
                log "Tagging $loaded_image -> $new_tag"
                docker tag "$loaded_image" "$new_tag"
                
                log "Pushing $new_tag"
                docker push "$new_tag"
            fi
        done
    fi
done

log "Verifying critical images are available..."
docker pull "$REGISTRY/$REGISTRY_NAMESPACE/operator:${CC_OPERATOR_VERSION:-v0.15.0}"
docker pull "$REGISTRY/$REGISTRY_NAMESPACE/kata-containers/kata-deploy:stable"
docker pull "$REGISTRY/$REGISTRY_NAMESPACE/reqs-payload:latest"

log "Image loading completed successfully"
EOF
    
    # Create deploy-operator script
    cat > "$scripts_dir/deploy-operator.sh" << 'EOF'
#!/bin/bash
set -euo pipefail

# Confidential Containers Operator Deployment Script
REGISTRY=${REGISTRY:-"your-artifactory.company.com"}
REGISTRY_NAMESPACE=${REGISTRY_NAMESPACE:-"confidential-containers"}
VERSION=${VERSION:-"v0.15.0"}
MANIFESTS_DIR=${MANIFESTS_DIR:-"./manifests"}
TARGET_NAMESPACE=${TARGET_NAMESPACE:-"confidential-containers-system"}
WORKER_NODE_LABEL=${WORKER_NODE_LABEL:-"node.kubernetes.io/worker"}
DEPLOY_TIMEOUT=${DEPLOY_TIMEOUT:-"600s"}

log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $*"
}

log "Deploying Confidential Containers Operator from Artifactory registry: $REGISTRY"

# Verify kubectl access
kubectl cluster-info || { log "ERROR: kubectl not configured properly"; exit 1; }

# Update image references in manifests
log "Updating image references..."
find "$MANIFESTS_DIR" -name "*.yaml" -exec sed -i.bak \
    -e "s|quay\.io/confidential-containers|$REGISTRY/$REGISTRY_NAMESPACE|g" \
    -e "s|quay\.io/kata-containers|$REGISTRY/$REGISTRY_NAMESPACE/kata-containers|g" \
    -e "s|gcr\.io|$REGISTRY/$REGISTRY_NAMESPACE/gcr.io|g" \
    -e "s|docker\.io|$REGISTRY/$REGISTRY_NAMESPACE/docker.io|g" {} \;

# Create namespace if it doesn't exist
kubectl create namespace "$TARGET_NAMESPACE" --dry-run=client -o yaml | kubectl apply -f -

# Deploy operator
log "Deploying operator..."
kubectl apply -f "$MANIFESTS_DIR/operator-release.yaml"

# Wait for operator to be ready
log "Waiting for operator to be ready..."
kubectl wait --for=condition=Available deployment/cc-operator-controller-manager \
    -n "$TARGET_NAMESPACE" --timeout="$DEPLOY_TIMEOUT"

# Label worker nodes if not already labeled
log "Ensuring worker nodes are labeled..."
kubectl get nodes --no-headers | awk '$3=="Ready" && $3!="master" && $3!="control-plane" {print $1}' | \
while read -r node; do
    kubectl label node "$node" "$WORKER_NODE_LABEL=" --overwrite
done

# Deploy default CCRuntime
log "Deploying CCRuntime..."
kubectl apply -f "$MANIFESTS_DIR/ccruntime-default.yaml"

# Wait for runtime installation
log "Waiting for runtime installation to complete..."
kubectl wait --for=condition=Ready pod -l app=cc-operator-daemon-install \
    -n "$TARGET_NAMESPACE" --timeout="$DEPLOY_TIMEOUT" || log "WARNING: Runtime installation may still be in progress"

# Verify deployment
log "Verifying deployment..."
kubectl get pods -n "$TARGET_NAMESPACE"
kubectl get runtimeclass
kubectl get ccruntime -A

log "Deployment completed successfully!"
EOF
    
    # Create verification script
    cat > "$scripts_dir/verify-deployment.sh" << 'EOF'
#!/bin/bash
set -euo pipefail

REGISTRY=${REGISTRY:-"your-artifactory.company.com"}
REGISTRY_NAMESPACE=${REGISTRY_NAMESPACE:-"confidential-containers"}
VERSION=${VERSION:-"v0.15.0"}
TARGET_NAMESPACE=${TARGET_NAMESPACE:-"confidential-containers-system"}

log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $*"
}

log "Verifying Confidential Containers Operator deployment..."

# Check operator status
log "Checking operator status..."
kubectl get deployment -n "$TARGET_NAMESPACE"

# Verify operator version
operator_image=$(kubectl get deployment cc-operator-controller-manager -n "$TARGET_NAMESPACE" -o jsonpath='{.spec.template.spec.containers[0].image}')
expected_image="$REGISTRY/$REGISTRY_NAMESPACE/operator:$VERSION"

if [[ "$operator_image" == "$expected_image" ]]; then
    log "✓ Operator version verified: $operator_image"
else
    log "✗ Operator version mismatch. Expected: $expected_image, Found: $operator_image"
fi

# Check runtime classes
log "Checking runtime classes..."
kubectl get runtimeclass

# Check CCRuntime status
log "Checking CCRuntime status..."
kubectl get ccruntime -A
kubectl describe ccruntime -A

# Test pod deployment
log "Testing confidential container deployment..."
cat << TESTPOD | kubectl apply -f -
apiVersion: v1
kind: Pod
metadata:
  name: cc-test-pod
  namespace: default
spec:
  runtimeClassName: kata
  containers:
  - name: test
    image: $REGISTRY/$REGISTRY_NAMESPACE/docker.io/library/busybox:latest
    command: ["sleep", "30"]
  restartPolicy: Never
TESTPOD

# Wait for pod and check status
kubectl wait --for=condition=Ready pod/cc-test-pod --timeout=120s || log "WARNING: Test pod failed to start"
kubectl get pod cc-test-pod -o wide
kubectl delete pod cc-test-pod

log "Verification completed!"
EOF
    
    # Make scripts executable
    chmod +x "$scripts_dir"/*.sh
    
    log "Deployment scripts created successfully"
}

create_configuration_templates() {
    log "Creating configuration templates..."
    
    local templates_dir="$BUNDLE_DIR/templates"
    mkdir -p "$templates_dir"
    
    # Create custom CCRuntime template
    cat > "$templates_dir/ccruntime-airgap.yaml" << EOF
apiVersion: confidentialcontainers.org/v1beta1
kind: CcRuntime
metadata:
  name: ccruntime-airgap
  namespace: ${TARGET_NAMESPACE}
spec:
  runtimeName: kata
  ccNodeSelector:
    matchLabels:
      ${WORKER_NODE_LABEL}: ""
  config:
    installType: bundle
    payloadImage: ${REGISTRY_HOST}/${REGISTRY_NAMESPACE}/kata-containers/kata-deploy:stable
    installDoneLabel:
      katacontainers.io/kata-runtime: "true"
    uninstallDoneLabel:
      katacontainers.io/kata-runtime: "cleanup"
    preInstall:
      image: ${REGISTRY_HOST}/${REGISTRY_NAMESPACE}/reqs-payload:latest
    postUninstall:
      image: ${REGISTRY_HOST}/${REGISTRY_NAMESPACE}/reqs-payload:latest
    environmentVariables:
      - name: "CONFIGURE_CC"
        value: "yes"
      - name: "INSTALL_OFFICIAL_CONTAINERD"
        value: "true"
      - name: "INSTALL_NYDUS_SNAPSHOTTER"
        value: "true"
EOF
    
    # Create containerd mirror configuration
    cat > "$templates_dir/containerd-mirrors.toml" << EOF
# Containerd configuration for airgapped environment
# Add this to your containerd config.toml

[plugins."io.containerd.grpc.v1.cri".registry.mirrors]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."quay.io"]
    endpoint = ["https://${REGISTRY_HOST}/${REGISTRY_NAMESPACE}/quay.io"]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."docker.io"]
    endpoint = ["https://${REGISTRY_HOST}/${REGISTRY_NAMESPACE}/docker.io"]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."gcr.io"]
    endpoint = ["https://${REGISTRY_HOST}/${REGISTRY_NAMESPACE}/gcr.io"]

[plugins."io.containerd.grpc.v1.cri".registry.configs]
  [plugins."io.containerd.grpc.v1.cri".registry.configs."${REGISTRY_HOST}".auth]
    username = "${ARTIFACTORY_USERNAME}"
    password = "${ARTIFACTORY_PASSWORD}"
EOF
    
    log "Configuration templates created successfully"
}

package_bundle() {
    log "Packaging airgap bundle..."
    
    cd "$WORK_DIR"
    
    # Create bundle metadata
    cat > "$BUNDLE_DIR/metadata.json" << EOF
{
  "version": "${CC_OPERATOR_VERSION}",
  "commit": "${CC_OPERATOR_COMMIT}",
  "kata_version": "${KATA_VERSION}",
  "build_date": "$(date -u +"%Y-%m-%d %H:%M:%S UTC")",
  "registry": "${REGISTRY_HOST}",
  "namespace": "${REGISTRY_NAMESPACE}",
  "components": {
    "coco_containerd": "${COCO_CONTAINERD_VERSION}",
    "official_containerd": "${OFFICIAL_CONTAINERD_VERSION}",
    "vfio_gpu_containerd": "${VFIO_GPU_CONTAINERD_VERSION}",
    "nydus_snapshotter": "${NYDUS_SNAPSHOTTER_VERSION}",
    "go_version": "${GO_VERSION}",
    "alpine_version": "${ALPINE_VERSION}"
  },
  "features": {
    "peerpods": ${ENABLE_PEERPODS},
    "enclave_cc": ${ENABLE_ENCLAVE_CC}
  }
}
EOF
    
    # Create README
    cat > "$BUNDLE_DIR/README.md" << EOF
# Confidential Containers Operator Airgap Bundle

This bundle contains all necessary components to deploy the Confidential Containers Operator v${CC_OPERATOR_VERSION} in an airgapped environment using JFrog Artifactory.

## Contents

- \`images/\` - Container image archives
- \`manifests/\` - Kubernetes manifests
- \`scripts/\` - Deployment automation scripts
- \`templates/\` - Configuration templates
- \`metadata.json\` - Build metadata

## Quick Start

1. Load images to Artifactory: \`./scripts/load-images.sh\`
2. Deploy operator: \`./scripts/deploy-operator.sh\`
3. Verify deployment: \`./scripts/verify-deployment.sh\`

## Configuration

Update environment variables in scripts before running:
- REGISTRY: Your Artifactory registry URL
- ARTIFACTORY_USERNAME: Your Artifactory username
- ARTIFACTORY_PASSWORD: Your Artifactory password/API key

Build Date: $(date -u +"%Y-%m-%d %H:%M:%S UTC")
Commit: ${CC_OPERATOR_COMMIT}
EOF
    
    # Create tarball
    local bundle_name="confidential-containers-operator-airgap-${CC_OPERATOR_VERSION}.tar.gz"
    tar -czf "$bundle_name" -C "$WORK_DIR" airgap-bundle/
    
    # Create checksum
    sha256sum "$bundle_name" > "${bundle_name}.sha256"
    
    log "Bundle created: $bundle_name"
    log "Checksum: ${bundle_name}.sha256"
    log "Bundle size: $(du -h "$bundle_name" | cut -f1)"
}

# =============================================================================
# Main Functions
# =============================================================================

show_config() {
    cat << EOF
=============================================================================
Confidential Containers Operator Airgap Builder Configuration
=============================================================================

Version Configuration:
  CC_OPERATOR_VERSION:      $CC_OPERATOR_VERSION
  CC_OPERATOR_COMMIT:       $CC_OPERATOR_COMMIT
  KATA_VERSION:             $KATA_VERSION

JFrog Artifactory Configuration:
  ARTIFACTORY_URL:          $ARTIFACTORY_URL
  ARTIFACTORY_REPO:         $ARTIFACTORY_REPO
  ARTIFACTORY_USERNAME:     $ARTIFACTORY_USERNAME
  REGISTRY_HOST:            $REGISTRY_HOST
  REGISTRY_NAMESPACE:       $REGISTRY_NAMESPACE

Build Configuration:
  WORK_DIR:                 $WORK_DIR
  BUNDLE_DIR:               $BUNDLE_DIR
  GO_VERSION:               $GO_VERSION
  ALPINE_VERSION:           $ALPINE_VERSION

Component Versions:
  COCO_CONTAINERD_VERSION:      $COCO_CONTAINERD_VERSION
  OFFICIAL_CONTAINERD_VERSION:  $OFFICIAL_CONTAINERD_VERSION
  VFIO_GPU_CONTAINERD_VERSION:  $VFIO_GPU_CONTAINERD_VERSION
  NYDUS_SNAPSHOTTER_VERSION:    $NYDUS_SNAPSHOTTER_VERSION

Features:
  ENABLE_PEERPODS:          $ENABLE_PEERPODS
  ENABLE_ENCLAVE_CC:        $ENABLE_ENCLAVE_CC

Deployment Configuration:
  TARGET_NAMESPACE:         $TARGET_NAMESPACE
  WORKER_NODE_LABEL:        $WORKER_NODE_LABEL
  DEPLOY_TIMEOUT:           $DEPLOY_TIMEOUT

=============================================================================
EOF
}

build_bundle() {
    log "Starting airgap bundle build process..."
    
    check_prerequisites
    setup_authentication
    prepare_workspace
    build_operator_images
    build_payload_images
    pull_external_images
    save_images
    generate_manifests
    create_deployment_scripts
    create_configuration_templates
    package_bundle
    
    log "Airgap bundle build completed successfully!"
    log "Bundle location: $WORK_DIR/confidential-containers-operator-airgap-${CC_OPERATOR_VERSION}.tar.gz"
}

deploy_from_bundle() {
    local bundle_path="${1:-}"
    if [[ -z "$bundle_path" ]]; then
        error "Bundle path required for deployment"
    fi
    
    log "Deploying from bundle: $bundle_path"
    
    # Extract bundle
    local deploy_dir="$WORK_DIR/deploy"
    mkdir -p "$deploy_dir"
    tar -xzf "$bundle_path" -C "$deploy_dir"
    
    cd "$deploy_dir/airgap-bundle"
    
    # Load images
    export REGISTRY="$REGISTRY_HOST"
    export REGISTRY_NAMESPACE="$REGISTRY_NAMESPACE"
    ./scripts/load-images.sh
    
    # Deploy operator
    ./scripts/deploy-operator.sh
    
    # Verify deployment
    ./scripts/verify-deployment.sh
    
    log "Deployment completed successfully!"
}

# =============================================================================
# Main Script
# =============================================================================

main() {
    local command="${1:-build}"
    
    case "$command" in
        "config")
            show_config
            ;;
        "build")
            build_bundle
            ;;
        "deploy")
            deploy_from_bundle "$2"
            ;;
        *)
            cat << EOF
Usage: $0 [command] [options]

Commands:
  config          Show current configuration
  build           Build airgap bundle (default)
  deploy <bundle> Deploy from airgap bundle

Environment Variables:
  See script header for full list of configurable variables

Examples:
  $0 config
  $0 build
  $0 deploy ./confidential-containers-operator-airgap-v0.15.0.tar.gz

For JFrog Artifactory configuration, set:
  export ARTIFACTORY_URL="https://your-artifactory.company.com"
  export REGISTRY_HOST="your-artifactory.company.com"
  export ARTIFACTORY_USERNAME="your-username"
  export ARTIFACTORY_PASSWORD="your-password"

EOF
            exit 1
            ;;
    esac
}

# Execute main function with all arguments
main "$@"
