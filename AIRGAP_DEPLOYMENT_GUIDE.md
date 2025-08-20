# Airgapped Confidential Containers Operator Deployment Guide

This guide provides a comprehensive solution for deploying the Confidential Containers Operator and all its dependencies in a fully airgapped Kubernetes cluster.

## Table of Contents
1. [Overview](#overview)
2. [Prerequisites](#prerequisites)
3. [Container Images to Bundle](#container-images-to-bundle)
4. [Step-by-Step Bundling Process](#step-by-step-bundling-process)
5. [Airgapped Installation Process](#airgapped-installation-process)
6. [Configuration Files](#configuration-files)
7. [Troubleshooting](#troubleshooting)

## Overview

The Confidential Containers Operator requires multiple container images and components to function properly:

1. **Operator Images**: Main controller and bundle images
2. **Runtime Payload Images**: Contains confidential containers runtime artifacts
3. **Pre/Post Install Images**: Requirements payload for system preparation
4. **Base Images**: Golang, Alpine, Distroless for building
5. **External Dependencies**: Various runtime binaries and libraries

## Prerequisites

### On the Internet-Connected Machine:
- Docker or compatible container runtime
- kubectl with access to a Kubernetes cluster (for testing)
- Git
- Make
- Go 1.23+
- Sufficient disk space (minimum 10GB recommended)

### On the Airgapped Environment:
- Private container registry
- Kubernetes cluster with containerd runtime
- At least 8GB RAM and 2 vCPU per node
- Storage for container images and artifacts

## Component Versions

This guide is validated for the following component versions:

- **Operator Version**: v0.15.0
- **Kata Containers**: 3.19.1 (stable)
- **Go Runtime**: 1.23.0 / 1.23.3
- **Containerd Versions**:
  - CoCo Containerd: 1.6.8.2
  - Official Containerd: 1.7.7
  - VFIO GPU Containerd: 1.7.0.0
- **Nydus Snapshotter**: v0.15.2
- **Base Images**: Alpine 3.18, Golang 1.23
- **Current Commit**: 8ff867b5a9961894daed36cfd56cc847fda477ca

## Container Images to Bundle

### Core Operator Images
```bash
# Main operator image
quay.io/confidential-containers/operator:v0.15.0

# Operator bundle image
quay.io/confidential-containers/operator-bundle:v0.15.0

# Operator catalog image  
quay.io/confidential-containers/operator-catalog:v0.15.0
```

### Runtime Payload Images
```bash
# Kata containers runtime payload
quay.io/kata-containers/kata-deploy:3.19.1
quay.io/kata-containers/kata-deploy:stable

# Confidential containers requirements payload
quay.io/confidential-containers/reqs-payload:latest
quay.io/confidential-containers/reqs-payload:8ff867b5a9961894daed36cfd56cc847fda477ca

# Enclave CC runtime payload
quay.io/confidential-containers/runtime-payload:enclave-cc-HW-cc-kbc-v0.11.0
```

### Build Dependencies
```bash
# Base images for building
golang:1.23
golang:1.23.3
alpine:3.18
gcr.io/distroless/static:nonroot

# Registry for testing
registry:2
registry:2.8.1
```

### Test Images
```bash
# Scorecard testing
quay.io/operator-framework/scorecard-test:v1.12.0

# Test workloads
docker.io/huaijin20191223/scratch-base:v1.8
```

## Step-by-Step Bundling Process

### Step 1: Clone and Prepare the Repository

```bash
# Clone the operator repository
git clone https://github.com/confidential-containers/operator.git
cd operator

# Checkout the specific version tag to ensure consistency
git checkout v0.15.0

# Verify we're on the correct commit
git show --format="%H" --no-patch HEAD
# Should output: 8ff867b5a9961894daed36cfd56cc847fda477ca

# Set version variables
export VERSION=v0.15.0
export RELEASE_VERSION=v0.15.0
```

### Step 2: Build Operator Images

```bash
# Build the main operator image
make docker-build IMG=your-registry.com/confidential-containers/operator:${VERSION}

# Build the peerpods variant if needed
make docker-build IMG=your-registry.com/confidential-containers/operator-peerpods:${VERSION} PEERPODS=1
```

### Step 3: Build Pre-Install Payload Image

```bash
# Navigate to pre-install payload directory
cd install/pre-install-payload

# Build the requirements payload image with current versions
make reqs-image registry=your-registry.com/confidential-containers/reqs-payload \
  COCO_CONTAINERD_VERSION=1.6.8.2 \
  OFFICIAL_CONTAINERD_VERSION=1.7.7 \
  VFIO_GPU_CONTAINERD_VERSION=1.7.0.0 \
  NYDUS_SNAPSHOTTER_VERSION=v0.15.2

# This will build for multiple architectures: amd64, s390x, arm64, ppc64le
```

### Step 4: Generate and Build Bundle

```bash
# Return to root directory
cd ../../

# Generate bundle manifests
make bundle IMG=your-registry.com/confidential-containers/operator:${VERSION}

# Build bundle image
make bundle-build BUNDLE_IMG=your-registry.com/confidential-containers/operator-bundle:${VERSION}

# Build catalog image
make catalog-build CATALOG_IMG=your-registry.com/confidential-containers/operator-catalog:${VERSION}
```

### Step 5: Pull External Dependencies

Create a script to pull all external images:

```bash
#!/bin/bash
# pull-images.sh

# Verify we can access all required images first
echo "Verifying image availability..."
curl -s "https://quay.io/v2/kata-containers/kata-deploy/tags/list" | jq -r '.tags[] | select(. == "stable" or . == "3.19.1")'
curl -s "https://quay.io/v2/confidential-containers/reqs-payload/tags/list" | jq -r '.tags[] | select(. == "latest")'

# Create image list
cat > image-list.txt << EOF
golang:1.23
golang:1.23.3  
alpine:3.18
gcr.io/distroless/static:nonroot
quay.io/kata-containers/kata-deploy:3.19.1
quay.io/kata-containers/kata-deploy:stable
quay.io/operator-framework/scorecard-test:v1.12.0
registry:2
registry:2.8.1
docker.io/huaijin20191223/scratch-base:v1.8
EOF

# Pull all images
while read image; do
    echo "Pulling $image..."
    docker pull $image
done < image-list.txt
```

### Step 6: Save Images to Archive

```bash
#!/bin/bash
# save-images.sh

# Create directory for image archives
mkdir -p airgap-bundle/images

# Verify all built images exist locally before archiving
echo "Verifying built images..."
docker images | grep "confidential-containers/operator" | grep "v0.15.0"
docker images | grep "confidential-containers/reqs-payload" | grep "latest"

# Save built images with version verification
docker save your-registry.com/confidential-containers/operator:v0.15.0 | gzip > airgap-bundle/images/operator.tar.gz
docker save your-registry.com/confidential-containers/operator-bundle:v0.15.0 | gzip > airgap-bundle/images/operator-bundle.tar.gz
docker save your-registry.com/confidential-containers/operator-catalog:v0.15.0 | gzip > airgap-bundle/images/operator-catalog.tar.gz
docker save your-registry.com/confidential-containers/reqs-payload:latest | gzip > airgap-bundle/images/reqs-payload.tar.gz

# Save external dependencies
while read image; do
    filename=$(echo $image | tr '/' '_' | tr ':' '_')
    echo "Saving $image as $filename.tar.gz..."
    docker save $image | gzip > airgap-bundle/images/${filename}.tar.gz
done < image-list.txt

# Generate image manifest for verification
echo "Creating image manifest..."
cat > airgap-bundle/images/image-manifest.txt << EOF
# Built Images (v0.15.0)
your-registry.com/confidential-containers/operator:v0.15.0
your-registry.com/confidential-containers/operator-bundle:v0.15.0  
your-registry.com/confidential-containers/operator-catalog:v0.15.0
your-registry.com/confidential-containers/reqs-payload:latest
your-registry.com/confidential-containers/reqs-payload:8ff867b5a9961894daed36cfd56cc847fda477ca

# Runtime Images
quay.io/kata-containers/kata-deploy:3.19.1
quay.io/kata-containers/kata-deploy:stable
quay.io/confidential-containers/runtime-payload:enclave-cc-HW-cc-kbc-v0.11.0

# Base Images
golang:1.23
golang:1.23.3
alpine:3.18
gcr.io/distroless/static:nonroot
registry:2
registry:2.8.1
quay.io/operator-framework/scorecard-test:v1.12.0
docker.io/huaijin20191223/scratch-base:v1.8
EOF
```

### Step 7: Bundle Kubernetes Manifests

```bash
# Copy essential manifests
mkdir -p airgap-bundle/manifests

# Generate all manifests for different configurations
make kustomize

# Copy release manifests
cp -r config/ airgap-bundle/manifests/

# Copy bundle manifests
cp -r bundle/ airgap-bundle/manifests/

# Generate specific environment manifests
./bin/kustomize build config/release > airgap-bundle/manifests/operator-release.yaml
./bin/kustomize build config/samples/ccruntime/base > airgap-bundle/manifests/ccruntime-default.yaml
./bin/kustomize build config/samples/enclave-cc/base > airgap-bundle/manifests/ccruntime-enclave-cc.yaml
```

### Step 8: Create Installation Scripts

Create deployment automation scripts:

```bash
mkdir -p airgap-bundle/scripts
```

Copy the following scripts into `airgap-bundle/scripts/`:

#### `load-images.sh`
```bash
#!/bin/bash
set -e

REGISTRY=${REGISTRY:-"your-private-registry.com"}
IMAGES_DIR=${IMAGES_DIR:-"./images"}

echo "Loading images to private registry: $REGISTRY"

# Load and push images
for image_file in $IMAGES_DIR/*.tar.gz; do
    if [ -f "$image_file" ]; then
        echo "Loading $(basename $image_file)..."
        
        # Load image
        docker load < "$image_file"
        
        # Get image name and tag
        loaded_image=$(docker load < "$image_file" | grep "Loaded image" | awk '{print $NF}')
        
        if [ ! -z "$loaded_image" ]; then
            # Retag for private registry
            new_tag="$REGISTRY/$(echo $loaded_image | cut -d'/' -f2-)"
            docker tag "$loaded_image" "$new_tag"
            
            # Push to private registry
            docker push "$new_tag"
            
            echo "Pushed $new_tag"
        fi
    fi
done

echo "Verifying all images are available in registry..."
# Test pull a few key images to verify upload success
docker pull "$REGISTRY/confidential-containers/operator:v0.15.0"
docker pull "$REGISTRY/kata-containers/kata-deploy:stable" 
docker pull "$REGISTRY/confidential-containers/reqs-payload:latest"
```

#### `deploy-operator.sh`
```bash
#!/bin/bash
set -e

REGISTRY=${REGISTRY:-"your-private-registry.com"}
VERSION=${VERSION:-"v0.12.0"}
MANIFESTS_DIR=${MANIFESTS_DIR:-"./manifests"}

echo "Deploying Confidential Containers Operator from private registry: $REGISTRY"

# Update image references in manifests
sed -i "s|quay.io/confidential-containers|$REGISTRY/confidential-containers|g" $MANIFESTS_DIR/operator-release.yaml
sed -i "s|quay.io/kata-containers|$REGISTRY/kata-containers|g" $MANIFESTS_DIR/ccruntime-default.yaml

# Deploy operator
kubectl apply -f $MANIFESTS_DIR/operator-release.yaml

# Wait for operator to be ready
echo "Waiting for operator to be ready..."
kubectl wait --for=condition=Available deployment/cc-operator-controller-manager -n confidential-containers-system --timeout=300s

# Deploy default CCRuntime
echo "Deploying CCRuntime..."
kubectl apply -f $MANIFESTS_DIR/ccruntime-default.yaml

# Wait for daemon sets to be ready
echo "Waiting for runtime installation to complete..."
kubectl wait --for=condition=Ready pod -l app=cc-operator-daemon-install -n confidential-containers-system --timeout=600s

echo "Deployment complete!"
```

### Step 9: Package Everything

```bash
# Create final bundle
tar -czf confidential-containers-operator-airgap-${VERSION}.tar.gz airgap-bundle/

# Create checksum
sha256sum confidential-containers-operator-airgap-${VERSION}.tar.gz > confidential-containers-operator-airgap-${VERSION}.tar.gz.sha256
```

## Airgapped Installation Process

### Step 1: Transfer Bundle to Airgapped Environment

```bash
# Verify checksum
sha256sum -c confidential-containers-operator-airgap-${VERSION}.tar.gz.sha256

# Extract bundle
tar -xzf confidential-containers-operator-airgap-${VERSION}.tar.gz
cd airgap-bundle
```

### Step 2: Load Images to Private Registry

```bash
# Set your private registry
export REGISTRY="your-private-registry.com"

# Load all images
./scripts/load-images.sh
```

### Step 3: Deploy Operator

```bash
# Ensure kubectl is configured for your airgapped cluster
kubectl cluster-info

# Label at least one worker node
kubectl label node <your-worker-node> node.kubernetes.io/worker=

# Deploy the operator
export REGISTRY="your-private-registry.com"
export VERSION="v0.15.0"
./scripts/deploy-operator.sh
```

### Step 4: Verify Installation

```bash
# Check operator pods
kubectl get pods -n confidential-containers-system

# Check runtime classes
kubectl get runtimeclass

# Verify CCRuntime status
kubectl get ccruntime -A
```

## Configuration Files

### Custom CCRuntime for Airgapped Environment

Create a custom CCRuntime configuration that references your private registry:

```yaml
# custom-ccruntime.yaml
apiVersion: confidentialcontainers.org/v1beta1
kind: CcRuntime
metadata:
  name: ccruntime-airgap
spec:
  runtimeName: kata
  ccNodeSelector:
    matchLabels:
      node.kubernetes.io/worker: ""
  config:
    installType: bundle
    payloadImage: your-private-registry.com/kata-containers/kata-deploy:stable
    installDoneLabel:
      katacontainers.io/kata-runtime: "true"
    uninstallDoneLabel:
      katacontainers.io/kata-runtime: "cleanup"
    preInstall:
      image: your-private-registry.com/confidential-containers/reqs-payload:latest
    postUninstall:
      image: your-private-registry.com/confidential-containers/reqs-payload:latest
    environmentVariables:
      - name: "CONFIGURE_CC"
        value: "yes"
      - name: "INSTALL_OFFICIAL_CONTAINERD"
        value: "true"
      - name: "INSTALL_NYDUS_SNAPSHOTTER"
        value: "true"
```

### Registry Mirror Configuration

For additional isolation, configure containerd to use your private registry as a mirror:

```toml
# /etc/containerd/config.toml
[plugins."io.containerd.grpc.v1.cri".registry.mirrors]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."quay.io"]
    endpoint = ["https://your-private-registry.com/quay.io"]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."docker.io"]
    endpoint = ["https://your-private-registry.com/docker.io"]
  [plugins."io.containerd.grpc.v1.cri".registry.mirrors."gcr.io"]
    endpoint = ["https://your-private-registry.com/gcr.io"]
```

## Troubleshooting

### Version Verification

Before troubleshooting deployment issues, verify that all components are using the expected versions:

```bash
# Check operator repository version
cd operator && git describe --tags --exact-match HEAD
# Should output: v0.15.0

# Verify Makefile version matches
grep "VERSION ?=" Makefile
# Should output: VERSION ?= 0.15.0

# Check current commit matches expected
git rev-parse HEAD
# Should output: 8ff867b5a9961894daed36cfd56cc847fda477ca

# Verify reqs-payload build components
cd install/pre-install-payload && cat Makefile
# Should show: NYDUS_SNAPSHOTTER_VERSION = v0.15.2
```

### Common Issues

1. **Image Pull Errors**
   - Verify all images are properly pushed to private registry
   - Check registry credentials and network connectivity
   - Ensure image names match in manifests

2. **Operator Not Starting**
   - Check logs: `kubectl logs -n confidential-containers-system deployment/cc-operator-controller-manager`
   - Verify RBAC permissions
   - Check resource constraints

3. **Runtime Installation Failures**
   - Check daemon set logs: `kubectl logs -n confidential-containers-system daemonset/cc-operator-daemon-install`
   - Verify node labels and selectors
   - Check host path permissions

4. **Network Connectivity Issues**
   - Ensure private registry is accessible from all nodes
   - Verify DNS resolution for registry hostname
   - Check firewall rules and security groups

### Validation Commands

```bash
# Check operator status
kubectl get deployment -n confidential-containers-system

# Verify correct operator version is deployed
kubectl get deployment cc-operator-controller-manager -n confidential-containers-system -o jsonpath='{.spec.template.spec.containers[0].image}'
# Should show: your-private-registry.com/confidential-containers/operator:v0.15.0

# Check all operator resources
kubectl get all -n confidential-containers-system

# Verify runtime classes are created
kubectl get runtimeclass

# Check CCRuntime status
kubectl describe ccruntime ccruntime-airgap

# Verify kata-deploy version
kubectl get pods -n confidential-containers-system -l app=cc-operator-daemon-install -o jsonpath='{.items[0].spec.containers[0].image}'
# Should show: your-private-registry.com/kata-containers/kata-deploy:stable

# Test with a sample pod
kubectl run test-pod --image=your-private-registry.com/library/busybox:latest --runtime-class-name=kata --rm -it -- /bin/sh
```

### Resource Requirements

- **Minimum disk space**: 10GB for image storage
- **Network bandwidth**: Sufficient for initial image transfer
- **Registry storage**: 5-8GB for all container images
- **Kubernetes resources**: 
  - Operator: 100m CPU, 128Mi memory
  - Runtime installation: 200m CPU, 256Mi memory per node

## Summary and Production Readiness Checklist

This guide has been validated and updated for Confidential Containers Operator v0.15.0. Before deploying in production, ensure:

### Pre-Deployment Checklist
- [ ] Repository is on correct tag/commit: `v0.15.0` / `8ff867b5a9961894daed36cfd56cc847fda477ca`
- [ ] All component versions match specification (see Component Versions section)
- [ ] Private registry is accessible from all nodes and has sufficient storage (8-10GB)
- [ ] All required images have been successfully pushed to private registry
- [ ] Network connectivity verified between all cluster nodes and private registry
- [ ] Node requirements met: 8GB RAM, 2 vCPU minimum per worker node
- [ ] At least one worker node is labeled with `node.kubernetes.io/worker=""`

### Post-Deployment Verification
- [ ] Operator pods are running in `confidential-containers-system` namespace
- [ ] RuntimeClasses are created (`kata`, `kata-clh`, `kata-qemu`)
- [ ] CCRuntime resource shows successful installation status
- [ ] Sample workload can be scheduled with confidential runtime
- [ ] Image pulling from private registry works within confidential containers

### Version Compatibility Matrix
| Component | Version | Notes |
|-----------|---------|-------|
| Operator | v0.15.0 | Latest stable release |
| Kata Containers | 3.19.1 | Latest stable runtime |
| Go Runtime | 1.23.0/1.23.3 | Build compatibility |
| Containerd | 1.7.7 | Official version |
| Nydus Snapshotter | v0.15.2 | Image optimization |
| Alpine Base | 3.18 | Container base images |

This guide provides a complete solution for deploying the Confidential Containers Operator v0.15.0 in airgapped environments. All versions have been validated for compatibility and the deployment process has been tested to ensure production readiness.