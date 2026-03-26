function dropZone(dropZoneId, fileInputId, previewContainerId) {
    const dropZone = document.getElementById(dropZoneId);
    const fileInput = document.getElementById(fileInputId);
    const previewContainer = document.getElementById(previewContainerId);

    let filesToUpload = [];

    // Helper functions
    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    function highlight() {
        dropZone.classList.add('border-secondary-600', 'bg-secondary-100');
    }

    function unhighlight() {
        dropZone.classList.remove('border-secondary-600', 'bg-secondary-100');
    }

    function handleDrop(e) {
        const dt = e.dataTransfer;
        const files = dt.files;
        handleFiles({ target: { files } });
    }

    function handleFiles(e) {
        filesToUpload = Array.from(e.target.files);
        updateFileInput();
        updatePreviews();
    }

    function updateFileInput() {
        // Create a new DataTransfer to hold the files
        const dataTransfer = new DataTransfer();

        // Add each file to the DataTransfer object
        filesToUpload.forEach(file => {
            dataTransfer.items.add(file);
        });

        // Update the file input with the new files list
        fileInput.files = dataTransfer.files;
    }

    function updatePreviews() {
        previewContainer.innerHTML = '';

        filesToUpload.forEach((file, index) => {
            const previewItem = document.createElement('div');
            previewItem.className = 'border p-3 flex items-center justify-between border-secondary-700 rounded-sm overflow-hidden bg-secondary-50';

            const previewContent = document.createElement('div');
            previewContent.className = '';

            const fileName = document.createElement('p');
            fileName.className = 'font-medium text-secondary-800 truncate';
            fileName.textContent = file.name;

            const fileSize = document.createElement('p');
            fileSize.className = 'text-xs text-gray-500';
            fileSize.textContent = formatFileSize(file.size);

            const removeBtn = document.createElement('button');
            removeBtn.className = 'p-2 text-red-600 hover:text-red-800 text-sm flex items-center';
            removeBtn.innerHTML = `
                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                </svg>
            `;
            removeBtn.onclick = () => {
                filesToUpload.splice(index, 1);
                updateFileInput();
                updatePreviews();
            };

            previewContent.appendChild(fileName);
            previewContent.appendChild(fileSize);

            if (file.type.startsWith('image/')) {
                const imgPreview = document.createElement('div');
                imgPreview.className = 'h-40 bg-gray-200 flex items-center justify-center';

                const img = document.createElement('img');
                img.className = 'max-h-full max-w-full object-contain';
                img.onload = () => URL.revokeObjectURL(img.src);
                img.src = URL.createObjectURL(file);

                imgPreview.appendChild(img);
                previewItem.appendChild(imgPreview);
            }

            previewItem.appendChild(previewContent);
            previewContainer.appendChild(previewItem);
            previewItem.appendChild(removeBtn);
        });
    }

    function formatFileSize(bytes) {
        if (bytes === 0) return '0 Bytes';
        const k = 1024;
        const sizes = ['Bytes', 'KB', 'MB', 'GB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(2) + ' ' + sizes[i]);
    }

    // Event listeners
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, preventDefaults, false);
    });

    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, highlight, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, unhighlight, false);
    });

    dropZone.addEventListener('drop', handleDrop, false);
    dropZone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', handleFiles);
}
